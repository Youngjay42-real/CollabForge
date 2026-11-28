from __future__ import annotations
import os
from dataclasses import dataclass
from urllib.parse import urlparse
from dotenv import load_dotenv
from solders.pubkey import Pubkey

PLACEHOLDER_PROGRAM = "Fg6PaFpoGXkYsidMpWxTWqkZgQfH9pJZ5Wj5GqZrmY5Z"


def normalize_origin(value: str, production: bool) -> str:
    """Accept Render's hostname variables as well as complete browser origins."""
    origin = value.strip().rstrip("/")
    if origin and "://" not in origin:
        origin = f"{'https' if production else 'http'}://{origin}"
    return origin


@dataclass
class Settings:
    database_url: str = "sqlite:///./collabforge.db"
    jwt_secret: str = ""
    app_origin: str = "http://localhost:3000"
    rpc_url: str = "https://api.devnet.solana.com"
    program_id: str = PLACEHOLDER_PROGRAM
    network: str = "devnet"
    app_env: str = "development"
    redis_url: str = ""
    jwt_minutes: int = 30
    cors_origins: str = "http://localhost:3000"
    admin_email: str = ""
    admin_password: str = ""

    @classmethod
    def from_env(cls) -> Settings:
        load_dotenv()
        app_env = os.getenv("ENVIRONMENT", "development")
        production = app_env == "production"
        database = os.getenv("DATABASE_URL", cls.database_url)
        if database.startswith("postgres://"):
            database = database.replace("postgres://", "postgresql+psycopg://", 1)
        elif database.startswith("postgresql://"):
            database = database.replace("postgresql://", "postgresql+psycopg://", 1)
        cors_origins = ",".join(
            normalize_origin(origin, production)
            for origin in os.getenv("CORS_ORIGINS", cls.cors_origins).split(",")
            if origin.strip()
        )
        app_origin = normalize_origin(os.getenv("AUTH_DOMAIN", ""), production)
        if not app_origin and cors_origins:
            app_origin = cors_origins.split(",", 1)[0]
        return cls(
            database_url=database,
            jwt_secret=os.getenv("JWT_SECRET", ""),
            app_origin=app_origin or cls.app_origin,
            rpc_url=os.getenv("SOLANA_RPC_URL", cls.rpc_url),
            program_id=os.getenv("PROGRAM_ID", cls.program_id),
            network=os.getenv("SOLANA_NETWORK", "devnet"),
            app_env=app_env,
            redis_url=os.getenv("REDIS_URL", ""),
            jwt_minutes=int(os.getenv("JWT_MINUTES", "30")),
            cors_origins=cors_origins or cls.cors_origins,
            admin_email=os.getenv("ADMIN_EMAIL", "").strip().lower(),
            admin_password=os.getenv("ADMIN_PASSWORD", ""),
        )

    @property
    def admin_enabled(self) -> bool:
        return bool(self.admin_email and self.admin_password)

    @property
    def domain(self) -> str:
        return urlparse(self.app_origin).netloc

    def validate(self) -> None:
        origin = urlparse(self.app_origin)
        if (
            origin.scheme not in {"http", "https"}
            or not origin.netloc
            or origin.path
            or origin.query
            or origin.fragment
            or origin.username
        ):
            raise RuntimeError(
                "AUTH_DOMAIN must be an HTTP(S) origin, such as http://localhost:3000."
            )
        if len(self.jwt_secret) < 32:
            raise RuntimeError(
                "Set JWT_SECRET to a private random value of at least 32 characters."
            )
        if not 1 <= self.jwt_minutes <= 120 or self.network not in {
            "devnet",
            "localnet",
        }:
            raise RuntimeError("Invalid session lifetime or Solana network.")
        Pubkey.from_string(self.program_id)
        if "*" in self.cors_origins:
            raise RuntimeError("CORS_ORIGINS must list explicit frontend origins.")
        if self.app_env == "production":
            if (
                origin.scheme != "https"
                or self.database_url.startswith("sqlite")
                or self.program_id == PLACEHOLDER_PROGRAM
            ):
                raise RuntimeError(
                    "Production requires HTTPS, Postgres, and the deployed PROGRAM_ID."
                )
