from __future__ import annotations
from datetime import datetime, timezone
from uuid import uuid4
from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    ForeignKey,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def now() -> datetime:
    return datetime.now(timezone.utc)


def aware(value: datetime) -> datetime:
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value


def uid() -> str:
    return str(uuid4())


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    wallet_address: Mapped[str | None] = mapped_column(String(44), unique=True)
    email: Mapped[str | None] = mapped_column(String(320), unique=True, index=True)
    password_hash: Mapped[str | None] = mapped_column(String(255))
    username: Mapped[str | None] = mapped_column(String(80))
    bio: Mapped[str | None] = mapped_column(Text)
    avatar_url: Mapped[str | None] = mapped_column(String(500))
    reputation_score: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Project(Base):
    __tablename__ = "projects"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    onchain_address: Mapped[str] = mapped_column(String(44), unique=True)
    creator_wallet: Mapped[str] = mapped_column(
        ForeignKey("users.wallet_address"), index=True
    )
    name: Mapped[str] = mapped_column(String(32))
    description: Mapped[str] = mapped_column(Text)
    funding_goal: Mapped[str] = mapped_column(String(20))
    total_funded: Mapped[str] = mapped_column(String(20), default="0")
    total_released: Mapped[str] = mapped_column(String(20), default="0")
    milestone_count: Mapped[int] = mapped_column(Integer)
    milestones_completed: Mapped[int] = mapped_column(Integer, default=0)
    funding_deadline: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), index=True
    )
    cancelled: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = mapped_column(String(16), default="funding", index=True)
    equity_mint: Mapped[str] = mapped_column(String(44))
    verifiers: Mapped[list[str]] = mapped_column(JSON, default=list)
    last_synced_slot: Mapped[int] = mapped_column(BigInteger, default=0)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=now, index=True
    )


class Contribution(Base):
    """One verified deposit per row; the chain PDA aggregates all deposits."""

    __tablename__ = "contributions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"), index=True)
    contributor_wallet: Mapped[str] = mapped_column(
        ForeignKey("users.wallet_address"), index=True
    )
    amount: Mapped[str] = mapped_column(String(20))
    multiplier: Mapped[int] = mapped_column(Integer)
    equity_earned: Mapped[str] = mapped_column(String(20))
    claimed: Mapped[bool] = mapped_column(Boolean, default=False)
    refunded: Mapped[bool] = mapped_column(Boolean, default=False)
    refund_signature: Mapped[str | None] = mapped_column(String(88), index=True)
    tx_signature: Mapped[str] = mapped_column(String(88), unique=True)
    chain_slot: Mapped[int] = mapped_column(BigInteger)
    contributor_equity_total: Mapped[str] = mapped_column(String(20))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Milestone(Base):
    __tablename__ = "milestones"
    __table_args__ = (UniqueConstraint("project_id", "index"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"), index=True)
    index: Mapped[int] = mapped_column(Integer)
    title: Mapped[str] = mapped_column(String(120))
    description: Mapped[str] = mapped_column(Text)
    completed: Mapped[bool] = mapped_column(Boolean, default=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    verifier_wallet: Mapped[str | None] = mapped_column(String(44))


class EquityClaim(Base):
    __tablename__ = "equity_claims"
    __table_args__ = (UniqueConstraint("contribution_id", "tx_signature"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    contribution_id: Mapped[str] = mapped_column(
        ForeignKey("contributions.id"), index=True
    )
    amount_minted: Mapped[str] = mapped_column(String(20))
    tx_signature: Mapped[str] = mapped_column(String(88), index=True)
    claimed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class AuthChallenge(Base):
    __tablename__ = "auth_challenges"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    wallet_address: Mapped[str] = mapped_column(String(44), index=True)
    message: Mapped[str] = mapped_column(Text)
    domain: Mapped[str] = mapped_column(String(255))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ProjectDraftPost(Base):
    """Unpublished project posts users can save and resume later."""

    __tablename__ = "project_drafts"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    name: Mapped[str] = mapped_column(String(32), default="")
    description: Mapped[str] = mapped_column(Text, default="")
    funding_goal_sol: Mapped[str] = mapped_column(String(32), default="")
    funding_deadline: Mapped[str] = mapped_column(String(32), default="")
    milestones: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class TransactionIntent(Base):
    __tablename__ = "transaction_intents"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"), index=True)
    kind: Mapped[str] = mapped_column(String(30))
    payload: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    consumed_signature: Mapped[str | None] = mapped_column(String(88), unique=True)


class TransactionReceipt(Base):
    __tablename__ = "transaction_receipts"
    signature: Mapped[str] = mapped_column(String(88), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"), index=True)
    intent_id: Mapped[str | None] = mapped_column(
        ForeignKey("transaction_intents.id"), unique=True
    )
    kind: Mapped[str] = mapped_column(String(30))
    result: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class ProjectInvitation(Base):
    __tablename__ = "project_invitations"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"), index=True)
    inviter_wallet: Mapped[str] = mapped_column(String(44))
    invitee_wallet: Mapped[str] = mapped_column(String(44), index=True)
    role: Mapped[str] = mapped_column(String(16))
    status: Mapped[str] = mapped_column(String(16), default="pending", index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    responded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ProjectMember(Base):
    __tablename__ = "project_members"
    __table_args__ = (UniqueConstraint("project_id", "wallet_address"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"), index=True)
    wallet_address: Mapped[str] = mapped_column(String(44), index=True)
    role: Mapped[str] = mapped_column(String(16))
    joined_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
