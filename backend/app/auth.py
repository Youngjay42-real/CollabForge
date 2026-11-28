from __future__ import annotations
import secrets
import base64 as b64
import hashlib
import hmac
import threading
import time
from collections import defaultdict, deque
from datetime import timedelta
from typing import Any
import base58
import jwt
from fastapi import APIRouter, Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from nacl.exceptions import BadSignatureError
from nacl.signing import VerifyKey
from redis import Redis
from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from .database import get_db
from .errors import ApiError, require
from .models import AuthChallenge, User, aware, now, uid
from .schemas import ChallengeInput, LoginInput, RegisterInput, VerifyInput

router = APIRouter(prefix="/auth", tags=["Authentication"])
bearer = HTTPBearer(auto_error=False)


class Limiter:
    """Redis coordinates replicas; the default is safe for one API process."""

    def __init__(self, redis_url: str = "") -> None:
        self.redis = Redis.from_url(redis_url) if redis_url else None
        self.windows: dict[str, deque[float]] = defaultdict(deque)
        self.lock = threading.Lock()

    def check(self, key: str, limit: int, seconds: int = 60) -> None:
        if self.redis:
            script = "local n=redis.call('INCR',KEYS[1]); if n==1 then redis.call('EXPIRE',KEYS[1],ARGV[1]) end; return n"
            try:
                count = self.redis.eval(
                    script,
                    1,
                    f"collabforge:rate:{key}:{int(time.time()) // seconds}",
                    seconds + 1,
                )
            except Exception as exc:
                raise ApiError(
                    "RATE_LIMIT_UNAVAILABLE", "Rate limit service unavailable.", 503
                ) from exc
            require(
                int(count) <= limit,
                "RATE_LIMITED",
                "Too many requests. Try again later.",
                429,
            )
            return
        current = time.monotonic()
        with self.lock:
            if len(self.windows) > 10000:
                for old in list(self.windows):
                    if (
                        not self.windows[old]
                        or self.windows[old][-1] < current - seconds
                    ):
                        del self.windows[old]
            window = self.windows[key]
            while window and window[0] <= current - seconds:
                window.popleft()
            require(
                len(window) < limit,
                "RATE_LIMITED",
                "Too many requests. Try again later.",
                429,
            )
            window.append(current)

    def close(self) -> None:
        if self.redis:
            self.redis.close()


def public_user(user: User) -> dict[str, Any]:
    return {
        "id": user.id,
        "wallet_address": user.wallet_address,
        "email": user.email,
        "username": user.username,
        "bio": user.bio,
        "avatar_url": user.avatar_url,
        "reputation_score": user.reputation_score,
        "created_at": aware(user.created_at),
    }


def limit_ip(request: Request, category: str, limit: int) -> None:
    host = request.client.host if request.client else "unknown"
    request.app.state.limiter.check(f"{category}:{host}", limit)


def limit_user(request: Request, user: User) -> None:
    request.app.state.limiter.check(f"write:{user.id}", 60)


def current_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: Session = Depends(get_db),
) -> User:
    if not credentials or credentials.scheme.lower() != "bearer":
        raise ApiError("UNAUTHENTICATED", "Sign in to your account.", 401)
    return decode_user(request, credentials.credentials, db)


def decode_user(request: Request, token: str, db: Session) -> User:
    settings = request.app.state.settings
    try:
        claims = jwt.decode(
            token,
            settings.jwt_secret,
            algorithms=["HS256"],
            issuer=settings.app_origin,
            audience="collabforge-api",
            options={"require": ["sub", "exp", "iat", "iss", "aud"]},
        )
        user = db.get(User, claims["sub"])
    except (jwt.PyJWTError, TypeError, ValueError):
        raise ApiError("INVALID_TOKEN", "Your session expired. Sign in again.", 401)
    require(user is not None, "INVALID_TOKEN", "Your session is invalid.", 401)
    return user


def optional_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: Session = Depends(get_db),
) -> User | None:
    if not credentials:
        return None
    require(credentials.scheme.lower() == "bearer", "INVALID_TOKEN", "Invalid session.", 401)
    return decode_user(request, credentials.credentials, db)


def password_hash(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=1 << 14, r=8, p=1)
    return "scrypt$" + b64.urlsafe_b64encode(salt).decode() + "$" + b64.urlsafe_b64encode(digest).decode()


def password_matches(password: str, encoded: str | None) -> bool:
    try:
        algorithm, salt_text, digest_text = (encoded or "").split("$")
        if algorithm != "scrypt":
            return False
        salt = b64.urlsafe_b64decode(salt_text)
        expected = b64.urlsafe_b64decode(digest_text)
        actual = hashlib.scrypt(password.encode(), salt=salt, n=1 << 14, r=8, p=1)
        return hmac.compare_digest(actual, expected)
    except (ValueError, TypeError):
        return False


def session_result(user: User, settings: Any) -> dict[str, Any]:
    issued = now()
    token = jwt.encode(
        {
            "sub": user.id,
            "iat": issued,
            "exp": issued + timedelta(minutes=settings.jwt_minutes),
            "iss": settings.app_origin,
            "aud": "collabforge-api",
        },
        settings.jwt_secret,
        algorithm="HS256",
    )
    return {
        "access_token": token,
        "token_type": "bearer",
        "expires_in": settings.jwt_minutes * 60,
        "user": public_user(user),
    }


def admin_session_result(settings: Any) -> dict[str, Any]:
    issued = now()
    token = jwt.encode(
        {
            "sub": "admin",
            "role": "admin",
            "iat": issued,
            "exp": issued + timedelta(minutes=settings.jwt_minutes),
            "iss": settings.app_origin,
            "aud": "collabforge-admin",
        },
        settings.jwt_secret,
        algorithm="HS256",
    )
    return {
        "access_token": token,
        "token_type": "bearer",
        "expires_in": settings.jwt_minutes * 60,
        "admin": {"email": settings.admin_email},
    }


def require_admin(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
) -> None:
    settings = request.app.state.settings
    require(
        settings.admin_enabled,
        "ADMIN_DISABLED",
        "Admin access is not configured.",
        503,
    )
    if not credentials or credentials.scheme.lower() != "bearer":
        raise ApiError("UNAUTHENTICATED", "Sign in as admin.", 401)
    try:
        claims = jwt.decode(
            credentials.credentials,
            settings.jwt_secret,
            algorithms=["HS256"],
            issuer=settings.app_origin,
            audience="collabforge-admin",
            options={"require": ["sub", "exp", "iat", "iss", "aud", "role"]},
        )
    except (jwt.PyJWTError, TypeError, ValueError):
        raise ApiError("INVALID_TOKEN", "Admin session expired. Sign in again.", 401)
    require(
        claims.get("role") == "admin" and claims.get("sub") == "admin",
        "FORBIDDEN",
        "Admin access required.",
        403,
    )


@router.post("/register", status_code=201)
def register(
    body: RegisterInput, request: Request, db: Session = Depends(get_db)
) -> dict[str, Any]:
    limit_ip(request, "register", 8)
    require(
        db.scalar(select(User.id).where(User.email == body.email)) is None,
        "EMAIL_EXISTS",
        "An account already exists for this email.",
        409,
    )
    user = User(
        email=body.email,
        password_hash=password_hash(body.password),
        username=body.username,
    )
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        if db.scalar(select(User.id).where(User.email == body.email)) is not None:
            raise ApiError(
                "EMAIL_EXISTS", "An account already exists for this email.", 409
            )
        raise ApiError(
            "ACCOUNT_CREATE_FAILED",
            "Could not create this account. Confirm the database schema is migrated, then retry.",
            500,
        )
    return session_result(user, request.app.state.settings)


@router.post("/login")
def login(
    body: LoginInput, request: Request, db: Session = Depends(get_db)
) -> dict[str, Any]:
    limit_ip(request, "login", 12)
    user = db.scalar(select(User).where(User.email == body.email))
    require(
        user is not None and password_matches(body.password, user.password_hash),
        "INVALID_LOGIN",
        "Email or password is incorrect.",
        401,
    )
    return session_result(user, request.app.state.settings)


@router.post("/challenge")
def challenge(
    body: ChallengeInput, request: Request, db: Session = Depends(get_db)
) -> dict[str, Any]:
    limit_ip(request, "challenge", 10)
    settings = request.app.state.settings
    issued, identity, nonce = now(), uid(), secrets.token_hex(24)
    expires = issued + timedelta(minutes=5)
    message = (
        f"{settings.domain} wants you to authenticate with your Solana wallet:\n{body.wallet_address}\n\n"
        "Verify wallet ownership for CollabForge project actions. This does not authorize a transaction.\n\n"
        f"URI: {settings.app_origin}\nVersion: 1\nChain ID: solana:{settings.network}\nNonce: {nonce}\n"
        f"Issued At: {issued.isoformat()}\nExpiration Time: {expires.isoformat()}\nRequest ID: {identity}"
    )
    db.execute(
        delete(AuthChallenge).where(
            AuthChallenge.expires_at < issued - timedelta(days=1)
        )
    )
    db.add(
        AuthChallenge(
            id=identity,
            wallet_address=body.wallet_address,
            domain=settings.domain,
            message=message,
            expires_at=expires,
        )
    )
    db.commit()
    return {"challenge_id": identity, "message": message, "expires_at": expires}


@router.post("/verify")
def verify(
    body: VerifyInput,
    request: Request,
    account: User | None = Depends(optional_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    limit_ip(request, "verify", 20)
    settings = request.app.state.settings
    item = db.get(AuthChallenge, body.challenge_id)
    require(item is not None, "INVALID_CHALLENGE", "Challenge not found.", 401)
    require(item.used_at is None, "CHALLENGE_USED", "Challenge was already used.", 409)
    require(
        aware(item.expires_at) > now() and item.domain == settings.domain,
        "CHALLENGE_EXPIRED",
        "Challenge expired.",
        401,
    )
    try:
        signature = base58.b58decode(body.signature)
        if len(signature) != 64:
            raise ValueError()
        VerifyKey(base58.b58decode(item.wallet_address)).verify(
            item.message.encode(), signature
        )
    except (ValueError, TypeError, BadSignatureError):
        raise ApiError("INVALID_SIGNATURE", "Wallet signature is invalid.", 401)
    claimed = db.execute(
        update(AuthChallenge)
        .where(
            AuthChallenge.id == item.id,
            AuthChallenge.used_at.is_(None),
            AuthChallenge.expires_at > now(),
        )
        .values(used_at=now())
        .execution_options(synchronize_session=False)
    ).rowcount
    require(
        claimed == 1, "CHALLENGE_USED", "Challenge expired or was already used.", 409
    )
    wallet_user = db.scalar(select(User).where(User.wallet_address == item.wallet_address))
    if account is not None:
        require(
            wallet_user is None or wallet_user.id == account.id,
            "WALLET_IN_USE",
            "This wallet is already linked to another account.",
            409,
        )
        require(
            account.wallet_address in {None, item.wallet_address},
            "WALLET_ALREADY_LINKED",
            "This account already has a different wallet.",
            409,
        )
        account.wallet_address = item.wallet_address
        user = account
    else:
        user = wallet_user
    if user is None:
        try:
            with db.begin_nested():
                user = User(wallet_address=item.wallet_address)
                db.add(user)
                db.flush()
        except IntegrityError:
            user = db.scalar(
                select(User).where(User.wallet_address == item.wallet_address)
            )
    db.commit()
    return session_result(user, settings)
