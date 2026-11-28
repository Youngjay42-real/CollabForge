from typing import Annotated
import re
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    HttpUrl,
    field_validator,
    model_validator,
)
from solders.pubkey import Pubkey

Money = Annotated[str, Field(strict=True, pattern=r"^[1-9][0-9]{0,19}$")]
Signature = Annotated[str, Field(min_length=64, max_length=88)]


def address(value: str) -> str:
    try:
        Pubkey.from_string(value)
    except ValueError as exc:
        raise ValueError("Invalid Solana public key.") from exc
    return value


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ChallengeInput(Input):
    wallet_address: str
    _wallet = field_validator("wallet_address")(address)


class VerifyInput(Input):
    challenge_id: str = Field(min_length=36, max_length=36)
    signature: Signature


def normalized_email(value: str) -> str:
    value = value.strip().lower()
    if len(value) > 320 or not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", value):
        raise ValueError("Enter a valid email address.")
    return value


class RegisterInput(Input):
    email: str
    password: str = Field(min_length=8, max_length=128)
    username: str = Field(min_length=1, max_length=80)
    _email = field_validator("email")(normalized_email)

    @field_validator("username")
    @classmethod
    def clean_username(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Username cannot be blank.")
        return value


class LoginInput(Input):
    email: str
    password: str = Field(min_length=1, max_length=128)
    _email = field_validator("email")(normalized_email)


class ProfileInput(Input):
    username: str | None = Field(default=None, min_length=1, max_length=80)
    bio: str | None = Field(default=None, max_length=2000)
    avatar_url: HttpUrl | None = None

    @field_validator("avatar_url")
    @classmethod
    def short_url(cls, value: HttpUrl | None) -> HttpUrl | None:
        if value and (len(str(value)) > 500 or value.scheme != "https"):
            raise ValueError("Use an HTTPS avatar URL shorter than 500 characters.")
        return value


class MilestoneInput(Input):
    title: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=2000)

    @field_validator("title")
    @classmethod
    def nonempty(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Title cannot be blank.")
        return value


class ProjectDraft(Input):
    name: str = Field(min_length=1, max_length=32)
    description: str = Field(min_length=1, max_length=5000)
    funding_goal: Money
    funding_deadline: int = Field(gt=0)
    milestones: list[MilestoneInput] = Field(min_length=1, max_length=10)

    @field_validator("name")
    @classmethod
    def seed_length(cls, value: str) -> str:
        if not value.strip() or len(value.encode()) > 32:
            raise ValueError("Name must contain 1–32 UTF-8 bytes.")
        return value

    @model_validator(mode="after")
    def goal_range(self) -> "ProjectDraft":
        if not len(self.milestones) <= int(self.funding_goal) <= ((1 << 64) - 1) // 2:
            raise ValueError("Invalid funding goal.")
        return self


class ProjectCreate(ProjectDraft):
    onchain_address: str
    tx_signature: Signature
    _address = field_validator("onchain_address")(address)


class ProjectListingCreate(ProjectDraft):
    """Off-chain project listing for the Pollar/hackathon publish path."""

    creator_wallet: str | None = None

    @field_validator("creator_wallet")
    @classmethod
    def optional_wallet(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        return address(value)


class ContributeInput(Input):
    amount: Money

    @field_validator("amount")
    @classmethod
    def amount_range(cls, value: str) -> str:
        if int(value) >= 1 << 64:
            raise ValueError("Amount exceeds u64.")
        return value


class ConfirmInput(Input):
    intent_id: str = Field(min_length=36, max_length=36)
    tx_signature: Signature


class VerifiersInput(Input):
    verifiers: list[str] = Field(max_length=5)

    @field_validator("verifiers")
    @classmethod
    def valid_verifiers(cls, value: list[str]) -> list[str]:
        for item in value:
            address(item)
        if len(set(value)) != len(value) or "11111111111111111111111111111111" in value:
            raise ValueError("Use unique, nonzero verifier public keys.")
        return value


class InvitationInput(Input):
    invitee_wallet: str
    role: str
    _wallet = field_validator("invitee_wallet")(address)

    @field_validator("role")
    @classmethod
    def valid_role(cls, value: str) -> str:
        if value not in {"contributor", "maintainer"}:
            raise ValueError("Role must be contributor or maintainer.")
        return value


class MemberRoleInput(Input):
    role: str

    @field_validator("role")
    @classmethod
    def valid_role(cls, value: str) -> str:
        if value not in {"contributor", "maintainer"}:
            raise ValueError("Role must be contributor or maintainer.")
        return value


class DraftMilestoneInput(Input):
    title: str = Field(default="", max_length=120)
    description: str = Field(default="", max_length=2000)


class SavedDraftInput(Input):
    name: str = Field(default="", max_length=32)
    description: str = Field(default="", max_length=5000)
    funding_goal_sol: str = Field(default="", max_length=32)
    funding_deadline: str = Field(default="", max_length=32)
    milestones: list[DraftMilestoneInput] = Field(default_factory=list, max_length=10)


class AdminLoginInput(Input):
    email: str
    password: str = Field(min_length=1, max_length=128)
    _email = field_validator("email")(normalized_email)
