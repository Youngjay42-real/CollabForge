from __future__ import annotations
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from alembic import command
from alembic.config import Config
from fastapi import Depends, FastAPI, Query, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import create_engine, event, func, inspect, select, text
from sqlalchemy.exc import IntegrityError, NoSuchTableError, SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool
from . import auth
from .auth import current_user, limit_user, public_user, require_admin
from .chain import SolanaChain, Snapshot
from .config import Settings
from .database import get_db
from .errors import ApiError, require
from .models import (
    Contribution,
    EquityClaim,
    Milestone,
    Project,
    ProjectDraftPost,
    ProjectInvitation,
    ProjectMember,
    TransactionIntent,
    TransactionReceipt,
    User,
    aware,
    now,
    uid,
)
from .schemas import (
    AdminLoginInput,
    ConfirmInput,
    ContributeInput,
    ProfileInput,
    ProjectCreate,
    ProjectDraft,
    ProjectListingCreate,
    InvitationInput,
    MemberRoleInput,
    SavedDraftInput,
    VerifiersInput,
)
from hashlib import sha256
from solders.keypair import Keypair


def apply_migrations(database_url: str) -> None:
    """Create/upgrade schema for empty hosts such as a fresh Neon database."""
    if ":memory:" in database_url:
        return
    root = Path(__file__).resolve().parents[1]
    config = Config(str(root / "alembic.ini"))
    config.set_main_option("script_location", str(root / "migrations"))
    previous = os.environ.get("DATABASE_URL")
    os.environ["DATABASE_URL"] = database_url
    try:
        command.upgrade(config, "head")
    finally:
        if previous is None:
            os.environ.pop("DATABASE_URL", None)
        else:
            os.environ["DATABASE_URL"] = previous


def ensure_account_schema(engine: Any) -> None:
    """Fail fast when the DB predates email/password accounts."""
    inspector = inspect(engine)
    try:
        columns = {column["name"] for column in inspector.get_columns("users")}
    except NoSuchTableError as exc:
        raise RuntimeError(
            "Database has no users table. Run `alembic upgrade head` "
            "(or redeploy so startup migrations can create the schema)."
        ) from exc
    required = {"email", "password_hash"}
    missing = sorted(required - columns)
    if missing:
        raise RuntimeError(
            "Database is missing account columns "
            + ", ".join(missing)
            + ". Run `alembic upgrade head` before starting the API."
        )
    nullable = {
        column["name"]: column["nullable"]
        for column in inspector.get_columns("users")
    }
    if not nullable.get("wallet_address", False):
        raise RuntimeError(
            "users.wallet_address must be nullable for email accounts. "
            "Run `alembic upgrade head` before starting the API."
        )


def prepare_database(engine: Any, database_url: str) -> None:
    try:
        apply_migrations(database_url)
    except Exception as exc:
        if not inspect(engine).has_table("users"):
            raise RuntimeError(
                "Could not migrate the database. Run `alembic upgrade head`."
            ) from exc
    ensure_account_schema(engine)


def contribution_view(item: Contribution) -> dict[str, Any]:
    return {
        key: getattr(item, key)
        for key in (
            "id",
            "project_id",
            "contributor_wallet",
            "amount",
            "multiplier",
            "equity_earned",
            "claimed",
            "refunded",
            "refund_signature",
            "tx_signature",
            "created_at",
        )
    }


def project_view(db: Session, project: Project) -> dict[str, Any]:
    result = {
        key: getattr(project, key)
        for key in (
            "id",
            "name",
            "description",
            "creator_wallet",
            "onchain_address",
            "equity_mint",
            "funding_goal",
            "total_funded",
            "total_released",
            "milestone_count",
            "milestones_completed",
            "funding_deadline",
            "cancelled",
            "status",
            "verifiers",
            "last_synced_slot",
            "created_at",
        )
    }
    result["milestones"] = [
        {
            key: getattr(m, key)
            for key in (
                "id",
                "index",
                "title",
                "description",
                "completed",
                "completed_at",
                "verifier_wallet",
            )
        }
        for m in db.scalars(
            select(Milestone)
            .where(Milestone.project_id == project.id)
            .order_by(Milestone.index)
        )
    ]
    result["contributor_count"] = db.scalar(
        select(func.count(func.distinct(Contribution.contributor_wallet))).where(
            Contribution.project_id == project.id
        )
    )
    result["members"] = [
        {
            "id": m.id,
            "wallet_address": m.wallet_address,
            "role": m.role,
            "joined_at": m.joined_at,
        }
        for m in db.scalars(
            select(ProjectMember)
            .where(ProjectMember.project_id == project.id)
            .order_by(ProjectMember.joined_at)
        )
    ]
    return result


def get_project(db: Session, project_id: str, locked: bool = False) -> Project:
    statement = select(Project).where(Project.id == project_id)
    if locked:
        statement = statement.with_for_update()
    project = db.scalar(statement)
    require(project is not None, "PROJECT_NOT_FOUND", "Project not found.", 404)
    return project


def sync_project(db: Session, project: Project, snapshot: Snapshot) -> None:
    state = snapshot.project
    require(
        state.creator == project.creator_wallet
        and state.name == project.name
        and state.funding_goal == int(project.funding_goal)
        and state.milestone_count == project.milestone_count
        and state.funding_deadline == int(aware(project.funding_deadline).timestamp())
        and state.equity_mint == project.equity_mint,
        "CHAIN_STATE_MISMATCH",
        "Project metadata does not match chain state.",
    )
    if snapshot.slot < project.last_synced_slot:
        return
    project.total_funded = str(state.total_funded)
    project.total_released = str(state.total_released)
    project.milestones_completed = state.completed_milestones
    project.verifiers = list(state.verifiers)
    project.cancelled = state.cancelled
    project.last_synced_slot = snapshot.slot
    project.status = (
        "cancelled"
        if state.cancelled
        else "completed"
        if state.completed_milestones == state.milestone_count
        else "active"
        if state.total_funded == state.funding_goal
        else "funding"
    )
    for m in db.scalars(select(Milestone).where(Milestone.project_id == project.id)):
        m.completed = m.index < state.completed_milestones


def reconcile_claims(db: Session, project: Project, user: User) -> None:
    """Intersect cumulative entitlement intervals; safe even with out-of-order ingestion."""
    receipts = db.scalars(
        select(TransactionReceipt).where(
            TransactionReceipt.project_id == project.id,
            TransactionReceipt.user_id == user.id,
            TransactionReceipt.kind == "claim_equity",
        )
    ).all()
    for c in db.scalars(
        select(Contribution).where(
            Contribution.project_id == project.id,
            Contribution.contributor_wallet == user.wallet_address,
        )
    ):
        end = int(c.contributor_equity_total)
        start = end - int(c.equity_earned)
        for receipt in receipts:
            claim_end = int(receipt.result["total_claimed"])
            claim_start = claim_end - int(receipt.result["amount"])
            overlap = max(0, min(end, claim_end) - max(start, claim_start))
            if (
                overlap
                and db.scalar(
                    select(EquityClaim).where(
                        EquityClaim.contribution_id == c.id,
                        EquityClaim.tx_signature == receipt.signature,
                    )
                )
                is None
            ):
                db.add(
                    EquityClaim(
                        contribution_id=c.id,
                        amount_minted=str(overlap),
                        tx_signature=receipt.signature,
                        claimed_at=datetime.fromtimestamp(
                            receipt.result["timestamp"], timezone.utc
                        ),
                    )
                )
            if claim_end >= end:
                c.claimed = True


def save_intent(
    request: Request,
    db: Session,
    project: Project,
    user: User,
    kind: str,
    payload: dict[str, Any],
    **estimates: Any,
) -> dict[str, Any]:
    item = TransactionIntent(
        project_id=project.id,
        user_id=user.id,
        kind=kind,
        payload=payload,
        expires_at=now() + timedelta(minutes=15),
    )
    db.add(item)
    db.commit()
    return {
        "intent_id": item.id,
        "instruction": request.app.state.chain.instruction(
            kind, user.wallet_address, project.onchain_address, **payload
        ),
        "expires_at": aware(item.expires_at),
        **estimates,
    }


def create_app(
    settings: Settings | None = None, chain: SolanaChain | None = None
) -> FastAPI:
    settings = settings or Settings.from_env()
    options: dict[str, Any] = {}
    if settings.database_url.startswith("sqlite"):
        options["connect_args"] = {"check_same_thread": False}
        if ":memory:" in settings.database_url:
            options["poolclass"] = StaticPool
    engine = create_engine(settings.database_url, pool_pre_ping=True, **options)
    if settings.database_url.startswith("sqlite"):

        @event.listens_for(engine, "connect")
        def enable_foreign_keys(connection: Any, _: Any) -> None:
            connection.execute("PRAGMA foreign_keys=ON")

    limiter = auth.Limiter(settings.redis_url)
    gateway = chain or SolanaChain(settings)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        settings.validate()
        prepare_database(engine, settings.database_url)
        yield
        gateway.close()
        limiter.close()
        engine.dispose()

    application = FastAPI(title="CollabForge API", version="1.0.0", lifespan=lifespan)
    application.state.settings = settings
    application.state.engine = engine
    application.state.sessions = sessionmaker(engine, expire_on_commit=False)
    application.state.chain = gateway
    application.state.limiter = limiter
    application.add_middleware(
        CORSMiddleware,
        allow_origins=[o.strip() for o in settings.cors_origins.split(",")],
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type"],
    )
    application.include_router(auth.router)

    @application.exception_handler(ApiError)
    async def api_error(_: Request, exc: ApiError) -> JSONResponse:
        return JSONResponse(
            {
                "error": {
                    "code": exc.code,
                    "message": exc.message,
                    "details": exc.details,
                }
            },
            status_code=exc.status,
        )

    @application.exception_handler(RequestValidationError)
    async def validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
        details = []
        for item in exc.errors():
            message = str(item.get("msg") or "Invalid value.")
            if message.lower().startswith("value error,"):
                message = message.split(",", 1)[1].strip()
            details.append({"field": list(item["loc"]), "message": message})
        return JSONResponse(
            {
                "error": {
                    "code": "VALIDATION_ERROR",
                    "message": details[0]["message"]
                    if details
                    else "Check the request fields.",
                    "details": details,
                }
            },
            status_code=422,
        )

    @application.exception_handler(IntegrityError)
    async def integrity_error(_: Request, __: IntegrityError) -> JSONResponse:
        return JSONResponse(
            {
                "error": {
                    "code": "CONFLICT",
                    "message": "This action or transaction was already recorded. Retry the same confirmation.",
                }
            },
            status_code=409,
        )

    @application.exception_handler(SQLAlchemyError)
    async def database_error(_: Request, __: SQLAlchemyError) -> JSONResponse:
        return JSONResponse(
            {
                "error": {
                    "code": "DATABASE_ERROR",
                    "message": "The database rejected this request. If account creation fails, run database migrations and retry.",
                }
            },
            status_code=500,
        )

    @application.exception_handler(Exception)
    async def unexpected_error(_: Request, __: Exception) -> JSONResponse:
        return JSONResponse(
            {
                "error": {
                    "code": "INTERNAL_ERROR",
                    "message": "Something went wrong on the server. Please retry.",
                }
            },
            status_code=500,
        )

    @application.middleware("http")
    async def headers(request: Request, call_next: Any) -> Any:
        try:
            if request.url.path != "/health":
                auth.limit_ip(request, "requests", 240)
        except ApiError as exc:
            return await api_error(request, exc)
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Cache-Control"] = "no-store"
        return response

    @application.get("/health")
    def health(db: Session = Depends(get_db)) -> dict[str, str]:
        db.execute(text("SELECT 1"))
        return {
            "status": "ok",
            "network": settings.network,
            "program_id": settings.program_id,
        }

    @application.get("/users/me")
    def me(user: User = Depends(current_user)) -> dict[str, Any]:
        return public_user(user)

    @application.patch("/users/me")
    def profile(
        body: ProfileInput,
        request: Request,
        user: User = Depends(current_user),
        db: Session = Depends(get_db),
    ) -> dict[str, Any]:
        limit_user(request, user)
        for key, value in body.model_dump(exclude_unset=True).items():
            setattr(
                user,
                key,
                str(value) if key == "avatar_url" and value is not None else value,
            )
        db.commit()
        return public_user(user)

    def draft_view(item: ProjectDraftPost) -> dict[str, Any]:
        return {
            "id": item.id,
            "name": item.name,
            "description": item.description,
            "funding_goal_sol": item.funding_goal_sol,
            "funding_deadline": item.funding_deadline,
            "milestones": item.milestones or [],
            "created_at": aware(item.created_at),
            "updated_at": aware(item.updated_at),
        }

    @application.get("/users/me/dashboard")
    def dashboard(
        user: User = Depends(current_user), db: Session = Depends(get_db)
    ) -> dict[str, Any]:
        contributions = db.scalars(
            select(Contribution)
            .where(Contribution.contributor_wallet == user.wallet_address)
            .order_by(Contribution.created_at.desc())
        ).all()
        drafts = db.scalars(
            select(ProjectDraftPost)
            .where(ProjectDraftPost.user_id == user.id)
            .order_by(ProjectDraftPost.updated_at.desc())
        ).all()
        return {
            "user": public_user(user),
            "projects": [
                project_view(db, p)
                for p in db.scalars(
                    select(Project).where(Project.creator_wallet == user.wallet_address)
                )
            ],
            "drafts": [draft_view(item) for item in drafts],
            "contributions": [
                {
                    **contribution_view(c),
                    "project_name": db.get(Project, c.project_id).name,
                }
                for c in contributions
            ],
            "invitations": [
                {
                    "id": invitation.id,
                    "project_id": invitation.project_id,
                    "project_name": db.get(Project, invitation.project_id).name,
                    "inviter_wallet": invitation.inviter_wallet,
                    "role": invitation.role,
                    "status": invitation.status,
                    "created_at": invitation.created_at,
                }
                for invitation in db.scalars(
                    select(ProjectInvitation)
                    .where(
                        ProjectInvitation.invitee_wallet == user.wallet_address,
                        ProjectInvitation.status == "pending",
                    )
                    .order_by(ProjectInvitation.created_at.desc())
                )
            ],
            "totals": {
                "contributed": str(
                    sum(int(c.amount) for c in contributions if not c.refunded)
                ),
                "equity_earned": str(
                    sum(int(c.equity_earned) for c in contributions if not c.refunded)
                ),
            },
        }

    @application.get("/projects/drafts")
    def list_drafts(
        user: User = Depends(current_user), db: Session = Depends(get_db)
    ) -> dict[str, Any]:
        items = db.scalars(
            select(ProjectDraftPost)
            .where(ProjectDraftPost.user_id == user.id)
            .order_by(ProjectDraftPost.updated_at.desc())
        ).all()
        return {"items": [draft_view(item) for item in items]}

    @application.post("/projects/drafts", status_code=201)
    def create_draft(
        body: SavedDraftInput,
        request: Request,
        user: User = Depends(current_user),
        db: Session = Depends(get_db),
    ) -> dict[str, Any]:
        limit_user(request, user)
        item = ProjectDraftPost(
            user_id=user.id,
            name=body.name.strip(),
            description=body.description.strip(),
            funding_goal_sol=body.funding_goal_sol.strip(),
            funding_deadline=body.funding_deadline.strip(),
            milestones=[m.model_dump() for m in body.milestones] or [
                {"title": "", "description": ""}
            ],
        )
        db.add(item)
        db.commit()
        return draft_view(item)

    @application.put("/projects/drafts/{draft_id}")
    def update_draft(
        draft_id: str,
        body: SavedDraftInput,
        request: Request,
        user: User = Depends(current_user),
        db: Session = Depends(get_db),
    ) -> dict[str, Any]:
        limit_user(request, user)
        item = db.get(ProjectDraftPost, draft_id)
        require(item is not None and item.user_id == user.id, "NOT_FOUND", "Draft not found.", 404)
        item.name = body.name.strip()
        item.description = body.description.strip()
        item.funding_goal_sol = body.funding_goal_sol.strip()
        item.funding_deadline = body.funding_deadline.strip()
        item.milestones = [m.model_dump() for m in body.milestones] or [
            {"title": "", "description": ""}
        ]
        item.updated_at = now()
        db.commit()
        return draft_view(item)

    @application.delete("/projects/drafts/{draft_id}", status_code=204)
    def delete_draft(
        draft_id: str,
        request: Request,
        user: User = Depends(current_user),
        db: Session = Depends(get_db),
    ) -> None:
        limit_user(request, user)
        item = db.get(ProjectDraftPost, draft_id)
        require(item is not None and item.user_id == user.id, "NOT_FOUND", "Draft not found.", 404)
        db.delete(item)
        db.commit()

    @application.get("/admin/status")
    def admin_status(request: Request) -> dict[str, bool]:
        return {"configured": request.app.state.settings.admin_enabled}

    @application.post("/admin/login")
    def admin_login(body: AdminLoginInput, request: Request) -> dict[str, Any]:
        settings = request.app.state.settings
        auth.limit_ip(request, "admin-login", 8)
        require(
            settings.admin_enabled,
            "ADMIN_DISABLED",
            "Set ADMIN_EMAIL and ADMIN_PASSWORD on the API service, then redeploy.",
            503,
        )
        require(
            body.email == settings.admin_email
            and body.password == settings.admin_password,
            "INVALID_LOGIN",
            "Admin email or password is incorrect.",
            401,
        )
        return auth.admin_session_result(settings)

    @application.get("/admin/overview")
    def admin_overview(
        _: None = Depends(require_admin), db: Session = Depends(get_db)
    ) -> dict[str, Any]:
        users = db.scalars(select(User).order_by(User.created_at.desc())).all()
        projects = db.scalars(select(Project).order_by(Project.created_at.desc())).all()
        drafts = db.scalars(
            select(ProjectDraftPost).order_by(ProjectDraftPost.updated_at.desc())
        ).all()
        contributions = db.scalars(
            select(Contribution).order_by(Contribution.created_at.desc()).limit(200)
        ).all()
        receipts = db.scalars(
            select(TransactionReceipt).order_by(TransactionReceipt.created_at.desc()).limit(200)
        ).all()
        return {
            "counts": {
                "users": len(users),
                "projects": len(projects),
                "drafts": len(drafts),
                "contributions": db.scalar(select(func.count()).select_from(Contribution)) or 0,
                "transactions": db.scalar(select(func.count()).select_from(TransactionReceipt))
                or 0,
            },
            "users": [public_user(user) for user in users],
            "projects": [project_view(db, project) for project in projects],
            "drafts": [
                {**draft_view(item), "user_id": item.user_id} for item in drafts
            ],
            "contributions": [
                {
                    **contribution_view(item),
                    "project_name": (
                        project.name
                        if (project := db.get(Project, item.project_id)) is not None
                        else None
                    ),
                }
                for item in contributions
            ],
            "transactions": [
                {
                    "signature": item.signature,
                    "user_id": item.user_id,
                    "project_id": item.project_id,
                    "kind": item.kind,
                    "result": item.result,
                    "created_at": aware(item.created_at),
                }
                for item in receipts
            ],
        }

    @application.get("/projects")
    def projects(
        page: int = Query(1, ge=1, le=100000),
        page_size: int = Query(12, ge=1, le=50),
        db: Session = Depends(get_db),
    ) -> dict[str, Any]:
        items = db.scalars(
            select(Project)
            .order_by(Project.created_at.desc(), Project.id)
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        return {
            "items": [project_view(db, p) for p in items],
            "total": db.scalar(select(func.count()).select_from(Project)),
            "page": page,
            "page_size": page_size,
        }

    @application.post("/projects/prepare")
    def prepare(
        body: ProjectDraft, request: Request, user: User = Depends(current_user)
    ) -> dict[str, Any]:
        limit_user(request, user)
        require(
            int(now().timestamp())
            < body.funding_deadline
            <= int(now().timestamp()) + 365 * 86400,
            "INVALID_DEADLINE",
            "Choose a funding deadline within the next year.",
        )
        address = str(gateway.project_address(user.wallet_address, body.name)[0])
        return {
            "onchain_address": address,
            "equity_mint": str(gateway.mint_address(address)[0]),
            "instruction": gateway.instruction(
                "initialize_project",
                user.wallet_address,
                address,
                name=body.name,
                funding_goal=body.funding_goal,
                milestone_count=len(body.milestones),
                funding_deadline=body.funding_deadline,
            ),
        }

    @application.post("/projects/listings", status_code=201)
    def create_listing(
        body: ProjectListingCreate,
        request: Request,
        user: User = Depends(current_user),
        db: Session = Depends(get_db),
    ) -> dict[str, Any]:
        """Publish a project to Explore without a browser-wallet chain signature."""
        limit_user(request, user)
        require(
            int(now().timestamp())
            < body.funding_deadline
            <= int(now().timestamp()) + 365 * 86400,
            "INVALID_DEADLINE",
            "Choose a funding deadline within the next year.",
        )
        wallet = body.creator_wallet
        if wallet:
            taken = db.scalar(select(User).where(User.wallet_address == wallet))
            require(
                taken is None or taken.id == user.id,
                "WALLET_IN_USE",
                "This payment wallet is already linked to another account.",
                409,
            )
            require(
                user.wallet_address in {None, wallet},
                "WALLET_ALREADY_LINKED",
                "This account already has a different wallet.",
                409,
            )
            user.wallet_address = wallet
        else:
            wallet = user.wallet_address or str(
                Keypair.from_seed(
                    sha256(f"collabforge:creator:{user.id}".encode()).digest()[:32]
                ).pubkey()
            )
            if user.wallet_address is None:
                user.wallet_address = wallet
        seed = sha256(f"collabforge:listing:{user.id}:{body.name}:{uid()}".encode()).digest()
        onchain = str(Keypair.from_seed(seed[:32]).pubkey())
        mint = str(Keypair.from_seed(sha256(f"mint:{onchain}".encode()).digest()[:32]).pubkey())
        while db.scalar(select(Project.id).where(Project.onchain_address == onchain)):
            seed = sha256(seed + b"retry").digest()
            onchain = str(Keypair.from_seed(seed[:32]).pubkey())
            mint = str(Keypair.from_seed(sha256(f"mint:{onchain}".encode()).digest()[:32]).pubkey())
        project = Project(
            creator_wallet=wallet,
            name=body.name,
            description=body.description,
            onchain_address=onchain,
            equity_mint=mint,
            funding_goal=body.funding_goal,
            milestone_count=len(body.milestones),
            funding_deadline=datetime.fromtimestamp(body.funding_deadline, timezone.utc),
            status="funding",
            last_synced_slot=0,
        )
        db.add(project)
        db.flush()
        db.add(
            ProjectMember(
                project_id=project.id,
                wallet_address=wallet,
                role="creator",
            )
        )
        for i, milestone in enumerate(body.milestones):
            db.add(
                Milestone(
                    project_id=project.id,
                    index=i,
                    title=milestone.title,
                    description=milestone.description,
                )
            )
        db.commit()
        return project_view(db, project)

    @application.post("/projects", status_code=201)
    def create_project(
        body: ProjectCreate,
        request: Request,
        user: User = Depends(current_user),
        db: Session = Depends(get_db),
    ) -> dict[str, Any]:
        limit_user(request, user)
        require(
            int(now().timestamp())
            < body.funding_deadline
            <= int(now().timestamp()) + 365 * 86400,
            "INVALID_DEADLINE",
            "Choose a funding deadline within the next year.",
        )
        receipt = db.get(TransactionReceipt, body.tx_signature)
        if receipt:
            require(
                receipt.kind == "initialize_project" and receipt.user_id == user.id,
                "TX_ALREADY_USED",
                "Transaction already used.",
                409,
            )
            existing = get_project(db, receipt.project_id)
            require(
                existing.onchain_address == body.onchain_address,
                "TX_ALREADY_USED",
                "Transaction belongs to another project.",
                409,
            )
            return project_view(db, existing)
        address = str(gateway.project_address(user.wallet_address, body.name)[0])
        require(
            address == body.onchain_address,
            "PDA_MISMATCH",
            "Project address does not match creator and name.",
        )
        tx = gateway.transaction(body.tx_signature)
        gateway.verify_instruction(
            tx,
            gateway.instruction(
                "initialize_project",
                user.wallet_address,
                address,
                name=body.name,
                funding_goal=body.funding_goal,
                milestone_count=len(body.milestones),
                funding_deadline=body.funding_deadline,
            ),
            user.wallet_address,
        )
        snapshot = gateway.snapshot(address, min_slot=tx.slot)
        s = snapshot.project
        require(
            s.creator == user.wallet_address
            and s.name == body.name
            and s.funding_goal == int(body.funding_goal)
            and s.milestone_count == len(body.milestones)
            and s.funding_deadline == body.funding_deadline,
            "CHAIN_STATE_MISMATCH",
            "Initialization does not match project.",
        )
        project = Project(
            creator_wallet=user.wallet_address,
            name=body.name,
            description=body.description,
            onchain_address=address,
            equity_mint=s.equity_mint,
            funding_goal=str(s.funding_goal),
            milestone_count=s.milestone_count,
            funding_deadline=datetime.fromtimestamp(s.funding_deadline, timezone.utc),
            last_synced_slot=0,
            created_at=datetime.fromtimestamp(tx.block_time, timezone.utc),
        )
        db.add(project)
        db.flush()
        db.add(
            ProjectMember(
                project_id=project.id,
                wallet_address=user.wallet_address,
                role="creator",
            )
        )
        for i, m in enumerate(body.milestones):
            db.add(
                Milestone(
                    project_id=project.id,
                    index=i,
                    title=m.title,
                    description=m.description,
                )
            )
        db.flush()
        sync_project(db, project, snapshot)
        db.add(
            TransactionReceipt(
                signature=body.tx_signature,
                user_id=user.id,
                project_id=project.id,
                kind="initialize_project",
                result={"project_id": project.id},
            )
        )
        db.commit()
        return project_view(db, project)

    @application.get("/projects/{project_id}")
    def detail(
        project_id: str, refresh: bool = False, db: Session = Depends(get_db)
    ) -> dict[str, Any]:
        p = get_project(db, project_id, refresh)
        if refresh:
            sync_project(db, p, gateway.snapshot(p.onchain_address))
            db.commit()
        return project_view(db, p)

    @application.get("/projects/{project_id}/contributions")
    def contributions(
        project_id: str,
        page: int = Query(1, ge=1),
        page_size: int = Query(25, ge=1, le=100),
        db: Session = Depends(get_db),
    ) -> dict[str, Any]:
        get_project(db, project_id)
        predicate = Contribution.project_id == project_id
        return {
            "items": [
                contribution_view(c)
                for c in db.scalars(
                    select(Contribution)
                    .where(predicate)
                    .order_by(Contribution.created_at.desc())
                    .offset((page - 1) * page_size)
                    .limit(page_size)
                )
            ],
            "total": db.scalar(
                select(func.count()).select_from(Contribution).where(predicate)
            ),
            "page": page,
            "page_size": page_size,
        }

    @application.post("/projects/{project_id}/contribute")
    def contribute(
        project_id: str,
        body: ContributeInput,
        request: Request,
        user: User = Depends(current_user),
        db: Session = Depends(get_db),
    ) -> dict[str, Any]:
        limit_user(request, user)
        p = get_project(db, project_id, True)
        snapshot = gateway.snapshot(p.onchain_address, user.wallet_address)
        sync_project(db, p, snapshot)
        s = snapshot.project
        amount = int(body.amount)
        require(
            not s.cancelled
            and int(now().timestamp()) < s.funding_deadline
            and s.completed_milestones == 0
            and s.total_funded < s.funding_goal,
            "FUNDING_CLOSED",
            "Funding has closed.",
            409,
        )
        require(
            s.total_funded + amount <= s.funding_goal,
            "FUNDING_CAP",
            "Contribution exceeds remaining funding.",
            409,
        )
        multiplier = 150 if s.total_funded * 2 < s.funding_goal else 100
        return save_intent(
            request,
            db,
            p,
            user,
            "contribute",
            {"amount": body.amount},
            estimated_equity=str(amount * multiplier // 100),
            estimated_multiplier_percent=multiplier,
        )

    @application.post("/projects/{project_id}/milestones/{index}/complete")
    def complete(
        project_id: str,
        index: int,
        request: Request,
        user: User = Depends(current_user),
        db: Session = Depends(get_db),
    ) -> dict[str, Any]:
        limit_user(request, user)
        p = get_project(db, project_id, True)
        snapshot = gateway.snapshot(p.onchain_address)
        sync_project(db, p, snapshot)
        s = snapshot.project
        require(
            user.wallet_address in (s.creator, *s.verifiers),
            "FORBIDDEN",
            "Creator or authorized verifier required.",
            403,
        )
        require(
            0 <= index < s.milestone_count and index == s.completed_milestones,
            "MILESTONE_ORDER",
            "Complete the next unfinished milestone.",
            409,
        )
        require(
            s.total_funded == s.funding_goal,
            "NOT_FULLY_FUNDED",
            "Project must be fully funded.",
            409,
        )
        return save_intent(
            request,
            db,
            p,
            user,
            "complete_milestone",
            {"milestone_index": index, "creator": s.creator},
        )

    @application.post("/projects/{project_id}/claim")
    def claim(
        project_id: str,
        request: Request,
        user: User = Depends(current_user),
        db: Session = Depends(get_db),
    ) -> dict[str, Any]:
        limit_user(request, user)
        p = get_project(db, project_id, True)
        snapshot = gateway.snapshot(p.onchain_address, user.wallet_address)
        sync_project(db, p, snapshot)
        c = snapshot.contribution
        available = c.equity_earned - c.equity_claimed if c else 0
        require(
            not snapshot.project.cancelled
            and snapshot.project.total_funded == snapshot.project.funding_goal
            and available > 0,
            "NOTHING_TO_CLAIM",
            "Equity becomes claimable after the project is fully funded.",
            409,
        )
        return save_intent(
            request, db, p, user, "claim_equity", {}, estimated_equity=str(available)
        )

    @application.post("/projects/{project_id}/verifiers")
    def verifiers(
        project_id: str,
        body: VerifiersInput,
        request: Request,
        user: User = Depends(current_user),
        db: Session = Depends(get_db),
    ) -> dict[str, Any]:
        limit_user(request, user)
        p = get_project(db, project_id, True)
        snapshot = gateway.snapshot(p.onchain_address)
        sync_project(db, p, snapshot)
        require(
            user.wallet_address == snapshot.project.creator,
            "FORBIDDEN",
            "Only the creator can set verifiers.",
            403,
        )
        return save_intent(
            request, db, p, user, "set_verifiers", {"verifiers": body.verifiers}
        )

    @application.post("/projects/{project_id}/cancel")
    def cancel_project(
        project_id: str,
        request: Request,
        user: User = Depends(current_user),
        db: Session = Depends(get_db),
    ) -> dict[str, Any]:
        limit_user(request, user)
        p = get_project(db, project_id, True)
        snapshot = gateway.snapshot(p.onchain_address)
        sync_project(db, p, snapshot)
        s = snapshot.project
        require(
            user.wallet_address == s.creator,
            "FORBIDDEN",
            "Only the creator can cancel this project.",
            403,
        )
        require(
            not s.cancelled
            and s.completed_milestones == 0
            and s.total_funded < s.funding_goal,
            "CANNOT_CANCEL",
            "Only an active, underfunded project can be cancelled.",
            409,
        )
        return save_intent(request, db, p, user, "cancel_project", {})

    @application.post("/projects/{project_id}/expire")
    def expire_project(
        project_id: str,
        request: Request,
        user: User = Depends(current_user),
        db: Session = Depends(get_db),
    ) -> dict[str, Any]:
        limit_user(request, user)
        p = get_project(db, project_id, True)
        snapshot = gateway.snapshot(p.onchain_address)
        sync_project(db, p, snapshot)
        s = snapshot.project
        require(
            not s.cancelled
            and s.completed_milestones == 0
            and s.total_funded < s.funding_goal
            and int(now().timestamp()) >= s.funding_deadline,
            "NOT_EXPIRED",
            "This project's funding deadline has not passed.",
            409,
        )
        return save_intent(request, db, p, user, "expire_project", {})

    @application.post("/projects/{project_id}/refund")
    def refund_contribution(
        project_id: str,
        request: Request,
        user: User = Depends(current_user),
        db: Session = Depends(get_db),
    ) -> dict[str, Any]:
        limit_user(request, user)
        p = get_project(db, project_id, True)
        snapshot = gateway.snapshot(p.onchain_address, user.wallet_address)
        sync_project(db, p, snapshot)
        c = snapshot.contribution
        require(
            snapshot.project.cancelled
            and c is not None
            and c.amount > 0
            and c.equity_claimed == 0,
            "NOTHING_TO_REFUND",
            "No refundable contribution is available.",
            409,
        )
        return save_intent(
            request,
            db,
            p,
            user,
            "refund_contribution",
            {},
            estimated_refund=str(c.amount),
        )

    @application.post("/projects/{project_id}/invitations", status_code=201)
    def invite_member(
        project_id: str,
        body: InvitationInput,
        request: Request,
        user: User = Depends(current_user),
        db: Session = Depends(get_db),
    ) -> dict[str, Any]:
        limit_user(request, user)
        p = get_project(db, project_id, True)
        require(
            user.wallet_address == p.creator_wallet,
            "FORBIDDEN",
            "Only the creator can invite team members.",
            403,
        )
        require(
            body.invitee_wallet != p.creator_wallet,
            "ALREADY_MEMBER",
            "The creator is already on the team.",
            409,
        )
        require(
            db.scalar(
                select(ProjectMember).where(
                    ProjectMember.project_id == p.id,
                    ProjectMember.wallet_address == body.invitee_wallet,
                )
            )
            is None,
            "ALREADY_MEMBER",
            "This wallet is already on the team.",
            409,
        )
        require(
            db.scalar(
                select(ProjectInvitation).where(
                    ProjectInvitation.project_id == p.id,
                    ProjectInvitation.invitee_wallet == body.invitee_wallet,
                    ProjectInvitation.status == "pending",
                )
            )
            is None,
            "INVITE_EXISTS",
            "A pending invitation already exists for this wallet.",
            409,
        )
        invitation = ProjectInvitation(
            project_id=p.id,
            inviter_wallet=user.wallet_address,
            invitee_wallet=body.invitee_wallet,
            role=body.role,
        )
        db.add(invitation)
        db.commit()
        return {
            "id": invitation.id,
            "project_id": p.id,
            "invitee_wallet": invitation.invitee_wallet,
            "role": invitation.role,
            "status": invitation.status,
            "created_at": invitation.created_at,
        }

    def invitation_for_user(
        db: Session, invitation_id: str, user: User
    ) -> ProjectInvitation:
        invitation = db.scalar(
            select(ProjectInvitation)
            .where(ProjectInvitation.id == invitation_id)
            .with_for_update()
        )
        require(
            invitation is not None and invitation.invitee_wallet == user.wallet_address,
            "INVITATION_NOT_FOUND",
            "Invitation not found.",
            404,
        )
        require(
            invitation.status == "pending",
            "INVITATION_CLOSED",
            "This invitation has already been answered.",
            409,
        )
        return invitation

    @application.post("/invitations/{invitation_id}/accept")
    def accept_invitation(
        invitation_id: str,
        request: Request,
        user: User = Depends(current_user),
        db: Session = Depends(get_db),
    ) -> dict[str, Any]:
        limit_user(request, user)
        invitation = invitation_for_user(db, invitation_id, user)
        require(
            db.scalar(
                select(ProjectMember).where(
                    ProjectMember.project_id == invitation.project_id,
                    ProjectMember.wallet_address == user.wallet_address,
                )
            )
            is None,
            "ALREADY_MEMBER",
            "This wallet is already on the team.",
            409,
        )
        invitation.status = "accepted"
        invitation.responded_at = now()
        member = ProjectMember(
            project_id=invitation.project_id,
            wallet_address=user.wallet_address,
            role=invitation.role,
        )
        db.add(member)
        db.commit()
        return {
            "project_id": invitation.project_id,
            "wallet_address": member.wallet_address,
            "role": member.role,
        }

    @application.post("/invitations/{invitation_id}/decline")
    def decline_invitation(
        invitation_id: str,
        request: Request,
        user: User = Depends(current_user),
        db: Session = Depends(get_db),
    ) -> dict[str, Any]:
        limit_user(request, user)
        invitation = invitation_for_user(db, invitation_id, user)
        invitation.status = "declined"
        invitation.responded_at = now()
        db.commit()
        return {"status": "declined"}

    @application.patch("/projects/{project_id}/members/{wallet_address}")
    def update_member(
        project_id: str,
        wallet_address: str,
        body: MemberRoleInput,
        request: Request,
        user: User = Depends(current_user),
        db: Session = Depends(get_db),
    ) -> dict[str, Any]:
        limit_user(request, user)
        p = get_project(db, project_id, True)
        require(
            user.wallet_address == p.creator_wallet,
            "FORBIDDEN",
            "Only the creator can change team roles.",
            403,
        )
        member = db.scalar(
            select(ProjectMember)
            .where(
                ProjectMember.project_id == p.id,
                ProjectMember.wallet_address == wallet_address,
            )
            .with_for_update()
        )
        require(
            member is not None and member.role != "creator",
            "MEMBER_NOT_FOUND",
            "Team member not found.",
            404,
        )
        member.role = body.role
        db.commit()
        return {"wallet_address": member.wallet_address, "role": member.role}

    @application.post("/projects/{project_id}/members/{wallet_address}/remove")
    def remove_member(
        project_id: str,
        wallet_address: str,
        request: Request,
        user: User = Depends(current_user),
        db: Session = Depends(get_db),
    ) -> dict[str, str]:
        limit_user(request, user)
        p = get_project(db, project_id, True)
        require(
            user.wallet_address == p.creator_wallet,
            "FORBIDDEN",
            "Only the creator can remove team members.",
            403,
        )
        member = db.scalar(
            select(ProjectMember)
            .where(
                ProjectMember.project_id == p.id,
                ProjectMember.wallet_address == wallet_address,
            )
            .with_for_update()
        )
        require(
            member is not None and member.role != "creator",
            "MEMBER_NOT_FOUND",
            "Team member not found.",
            404,
        )
        db.delete(member)
        db.commit()
        return {"status": "removed"}

    @application.post("/projects/{project_id}/confirm")
    def confirm(
        project_id: str,
        body: ConfirmInput,
        request: Request,
        user: User = Depends(current_user),
        db: Session = Depends(get_db),
    ) -> dict[str, Any]:
        limit_user(request, user)
        intent = db.scalar(
            select(TransactionIntent)
            .where(TransactionIntent.id == body.intent_id)
            .with_for_update()
        )
        require(
            intent is not None
            and intent.user_id == user.id
            and intent.project_id == project_id,
            "INTENT_NOT_FOUND",
            "Transaction intent not found.",
            404,
        )
        p = get_project(db, project_id, True)
        if intent.consumed_signature:
            require(
                intent.consumed_signature == body.tx_signature,
                "INTENT_USED",
                "Intent already confirmed.",
                409,
            )
            return {
                **db.get(TransactionReceipt, body.tx_signature).result,
                "project": project_view(db, p),
            }
        require(
            db.get(TransactionReceipt, body.tx_signature) is None,
            "TX_ALREADY_USED",
            "Transaction already recorded.",
            409,
        )
        tx = gateway.transaction(body.tx_signature)
        require(
            aware(intent.created_at).timestamp() - 60
            <= tx.block_time
            <= aware(intent.expires_at).timestamp(),
            "INTENT_EXPIRED",
            "Transaction executed outside intent validity.",
            409,
        )
        gateway.verify_instruction(
            tx,
            gateway.instruction(
                intent.kind, user.wallet_address, p.onchain_address, **intent.payload
            ),
            user.wallet_address,
        )
        contributor_action = intent.kind in {
            "contribute",
            "claim_equity",
            "refund_contribution",
        }
        snapshot = gateway.snapshot(
            p.onchain_address,
            user.wallet_address if contributor_action else None,
            min_slot=tx.slot,
            token=intent.kind == "claim_equity",
        )
        sync_project(db, p, snapshot)
        result = {
            "kind": intent.kind,
            "project_id": project_id,
            "tx_signature": body.tx_signature,
        }
        if intent.kind == "contribute":
            e = gateway.event(tx, "ContributionAdded")
            gateway.validate_event(
                e,
                p.onchain_address,
                user.wallet_address,
                snapshot,
                amount=int(intent.payload["amount"]),
            )
            db.add(
                Contribution(
                    project_id=p.id,
                    contributor_wallet=user.wallet_address,
                    amount=str(e["amount"]),
                    multiplier=150 if e["is_early"] else 100,
                    equity_earned=str(e["equity_awarded"]),
                    claimed=e["contributor_equity_earned"]
                    <= snapshot.contribution.equity_claimed,
                    tx_signature=body.tx_signature,
                    chain_slot=tx.slot,
                    contributor_equity_total=str(e["contributor_equity_earned"]),
                    created_at=datetime.fromtimestamp(tx.block_time, timezone.utc),
                )
            )
            result.update(
                amount=str(e["amount"]),
                equity_awarded=str(e["equity_awarded"]),
                multiplier_percent=150 if e["is_early"] else 100,
            )
        elif intent.kind == "claim_equity":
            e = gateway.event(tx, "EquityClaimed")
            gateway.validate_event(e, p.onchain_address, user.wallet_address, snapshot)
            result.update(
                amount=str(e["amount"]),
                total_claimed=str(e["total_claimed"]),
                timestamp=e["timestamp"],
            )
        elif intent.kind == "refund_contribution":
            e = gateway.event(tx, "ContributionRefunded")
            gateway.validate_event(e, p.onchain_address, user.wallet_address, snapshot)
            for contribution in db.scalars(
                select(Contribution).where(
                    Contribution.project_id == p.id,
                    Contribution.contributor_wallet == user.wallet_address,
                    Contribution.refunded.is_(False),
                )
            ):
                contribution.refunded = True
                contribution.refund_signature = body.tx_signature
            result.update(amount=str(e["amount"]), timestamp=e["timestamp"])
        elif intent.kind in {"cancel_project", "expire_project"}:
            event_name = (
                "ProjectCancelled"
                if intent.kind == "cancel_project"
                else "ProjectExpired"
            )
            e = gateway.event(tx, event_name)
            require(
                e["project"] == p.onchain_address
                and e["authority"] == user.wallet_address
                and snapshot.project.cancelled,
                "INVALID_EVENT",
                "Project status event does not match chain state.",
            )
            result.update(timestamp=e["timestamp"])
        elif intent.kind == "complete_milestone":
            index = intent.payload["milestone_index"]
            require(
                snapshot.project.completed_milestones > index,
                "CHAIN_STATE_MISMATCH",
                "Milestone not reflected on chain.",
            )
            m = db.scalar(
                select(Milestone).where(
                    Milestone.project_id == p.id, Milestone.index == index
                )
            )
            m.completed_at = datetime.fromtimestamp(tx.block_time, timezone.utc)
            m.verifier_wallet = user.wallet_address
        intent.consumed_signature = body.tx_signature
        db.add(
            TransactionReceipt(
                signature=body.tx_signature,
                user_id=user.id,
                project_id=p.id,
                intent_id=intent.id,
                kind=intent.kind,
                result=jsonable_encoder(result),
            )
        )
        db.flush()
        reconcile_claims(db, p, user)
        db.commit()
        return {**result, "project": project_view(db, p)}

    return application


app = create_app()
