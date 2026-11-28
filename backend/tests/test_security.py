from __future__ import annotations
import base64
import struct
import time
from dataclasses import replace
from datetime import timedelta
from typing import Any, Iterator
import base58
import pytest
from fastapi.testclient import TestClient
from nacl.signing import SigningKey
from sqlalchemy import select
from app.chain import (
    ContributionState,
    ProjectState,
    Snapshot,
    SolanaChain,
    DEVNET_GENESIS,
    MAINNET_GENESIS,
    Transaction,
    discriminator,
    pk,
)
from app.config import Settings
from app.errors import ApiError
from app.main import create_app
from app.models import (
    AuthChallenge,
    Base,
    Contribution,
    EquityClaim,
    TransactionReceipt,
    now,
)


def signature(byte: int) -> str:
    return base58.b58encode(bytes([byte]) * 64).decode()


def test_render_hostname_environment_is_normalized(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("AUTH_DOMAIN", "collabforge-web.onrender.com")
    monkeypatch.setenv("CORS_ORIGINS", "collabforge-web.onrender.com")
    settings = Settings.from_env()
    assert settings.app_origin == "https://collabforge-web.onrender.com"
    assert settings.cors_origins == "https://collabforge-web.onrender.com"


def test_unmigrated_schema_blocks_startup(tmp_path) -> None:
    database = tmp_path / "old.db"
    settings = Settings(
        database_url=f"sqlite:///{database}",
        jwt_secret="test-secret-" * 5,
        app_origin="http://localhost:3000",
        cors_origins="http://localhost:3000",
    )
    from sqlalchemy import create_engine, text

    engine = create_engine(settings.database_url)
    with engine.begin() as conn:
        conn.execute(
            text(
                """
                CREATE TABLE users (
                  id VARCHAR(36) PRIMARY KEY,
                  wallet_address VARCHAR(44) NOT NULL UNIQUE,
                  username VARCHAR(80),
                  bio TEXT,
                  avatar_url VARCHAR(500),
                  reputation_score INTEGER NOT NULL DEFAULT 0,
                  created_at TIMESTAMP NOT NULL
                )
                """
            )
        )
    engine.dispose()
    app = create_app(settings, StubChain(settings))
    with pytest.raises(RuntimeError, match="missing account columns"):
        with TestClient(app):
            pass


def test_empty_database_migrates_on_startup(tmp_path) -> None:
    database = tmp_path / "empty.db"
    settings = Settings(
        database_url=f"sqlite:///{database}",
        jwt_secret="test-secret-" * 5,
        app_origin="http://localhost:3000",
        cors_origins="http://localhost:3000",
    )
    app = create_app(settings, StubChain(settings))
    with TestClient(app) as client:
        created = client.post(
            "/auth/register",
            json={
                "email": "neon@example.com",
                "password": "correct-horse-42",
                "username": "Neon",
            },
        )
        assert created.status_code == 201, created.text
        assert created.json()["user"]["email"] == "neon@example.com"


def test_pollar_listing_publish_appears_on_explore(environment) -> None:
    _, client, _ = environment
    account = client.post(
        "/auth/register",
        json={
            "email": "publisher@example.com",
            "password": "correct-horse-42",
            "username": "Publisher",
        },
    ).json()
    headers = {"Authorization": "Bearer " + account["access_token"]}
    wallet = base58.b58encode(bytes(SigningKey(bytes([41]) * 32).verify_key)).decode()
    deadline = int(time.time()) + 40 * 86400
    created = client.post(
        "/projects/listings",
        headers=headers,
        json={
            "name": "Live Listing",
            "description": "Visible on Explore without Phantom.",
            "funding_goal": "2000000000",
            "funding_deadline": deadline,
            "milestones": [{"title": "Ship demo", "description": "Working UI"}],
            "creator_wallet": wallet,
        },
    )
    assert created.status_code == 201, created.text
    assert created.json()["name"] == "Live Listing"
    listed = client.get("/projects")
    assert listed.status_code == 200
    assert any(item["name"] == "Live Listing" for item in listed.json()["items"])
    me = client.get("/users/me", headers=headers).json()
    assert me["wallet_address"] == wallet


def test_listing_publish_without_pollar_wallet(environment) -> None:
    _, client, _ = environment
    account = client.post(
        "/auth/register",
        json={
            "email": "nowallet@example.com",
            "password": "correct-horse-42",
            "username": "NoWallet",
        },
    ).json()
    headers = {"Authorization": "Bearer " + account["access_token"]}
    created = client.post(
        "/projects/listings",
        headers=headers,
        json={
            "name": "No Wallet Yet",
            "description": "Publish even when Pollar provisioning is disabled.",
            "funding_goal": "1500000000",
            "funding_deadline": int(time.time()) + 40 * 86400,
            "milestones": [{"title": "Demo", "description": ""}],
        },
    )
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["name"] == "No Wallet Yet"
    assert body["creator_wallet"]
    listed = client.get("/projects").json()["items"]
    assert any(item["name"] == "No Wallet Yet" for item in listed)


def test_project_draft_save_and_admin_overview(environment, monkeypatch) -> None:
    _, client, _ = environment
    account = client.post(
        "/auth/register",
        json={
            "email": "drafter@example.com",
            "password": "correct-horse-42",
            "username": "Drafter",
        },
    ).json()
    headers = {"Authorization": "Bearer " + account["access_token"]}
    created = client.post(
        "/projects/drafts",
        headers=headers,
        json={
            "name": "Half-built",
            "description": "Still writing this.",
            "funding_goal_sol": "2",
            "funding_deadline": "2030-01-01",
            "milestones": [{"title": "First cut", "description": ""}],
        },
    )
    assert created.status_code == 201, created.text
    drafts = client.get("/projects/drafts", headers=headers)
    assert drafts.status_code == 200
    assert drafts.json()["items"][0]["name"] == "Half-built"
    dashboard = client.get("/users/me/dashboard", headers=headers)
    assert dashboard.status_code == 200
    assert dashboard.json()["drafts"][0]["name"] == "Half-built"
    monkeypatch.setenv("ADMIN_EMAIL", "ops@collabforge.test")
    monkeypatch.setenv("ADMIN_PASSWORD", "ops-secret-42")
    from app.config import Settings

    client.app.state.settings = Settings(
        database_url=client.app.state.settings.database_url,
        jwt_secret=client.app.state.settings.jwt_secret,
        app_origin=client.app.state.settings.app_origin,
        cors_origins=client.app.state.settings.cors_origins,
        program_id=client.app.state.settings.program_id,
        admin_email="ops@collabforge.test",
        admin_password="ops-secret-42",
    )
    denied = client.post(
        "/admin/login",
        json={"email": "ops@collabforge.test", "password": "wrong"},
    )
    assert denied.status_code == 401
    admin = client.post(
        "/admin/login",
        json={"email": "ops@collabforge.test", "password": "ops-secret-42"},
    )
    assert admin.status_code == 200, admin.text
    overview = client.get(
        "/admin/overview",
        headers={"Authorization": "Bearer " + admin.json()["access_token"]},
    )
    assert overview.status_code == 200, overview.text
    body = overview.json()
    assert body["counts"]["users"] >= 1
    assert body["counts"]["drafts"] >= 1
    assert any(item["name"] == "Half-built" for item in body["drafts"])


def test_invalid_register_email_returns_clear_ui_message(environment) -> None:
    _, client, _ = environment
    response = client.post(
        "/auth/register",
        json={
            "email": "test@gmail",
            "password": "password1",
            "username": "Test",
        },
    )
    assert response.status_code == 422, response.text
    body = response.json()["error"]
    assert body["message"] == "Enter a valid email address."
    assert body["details"][0]["message"] == "Enter a valid email address."


def test_regular_account_registration_login_and_wallet_link(environment) -> None:
    _, client, _ = environment
    account = {
        "email": "Builder@Example.com",
        "password": "correct-horse-42",
        "username": "Builder",
    }
    created = client.post("/auth/register", json=account)
    assert created.status_code == 201, created.text
    assert created.json()["user"]["email"] == "builder@example.com"
    assert created.json()["user"]["wallet_address"] is None
    duplicate = client.post("/auth/register", json=account)
    assert duplicate.status_code == 409
    assert client.post(
        "/auth/login",
        json={"email": account["email"], "password": "wrong"},
    ).status_code == 401
    logged_in = client.post(
        "/auth/login",
        json={"email": account["email"], "password": account["password"]},
    )
    token = logged_in.json()["access_token"]
    dashboard = client.get(
        "/users/me/dashboard",
        headers={"Authorization": "Bearer " + token},
    )
    assert dashboard.status_code == 200, dashboard.text
    assert dashboard.json()["projects"] == []
    key = SigningKey(bytes([29]) * 32)
    wallet = base58.b58encode(bytes(key.verify_key)).decode()
    challenge = client.post("/auth/challenge", json={"wallet_address": wallet}).json()
    signed = base58.b58encode(
        key.sign(challenge["message"].encode()).signature
    ).decode()
    linked = client.post(
        "/auth/verify",
        headers={"Authorization": "Bearer " + token},
        json={"challenge_id": challenge["challenge_id"], "signature": signed},
    )
    assert linked.status_code == 200, linked.text
    assert linked.json()["user"]["wallet_address"] == wallet


class StubChain(SolanaChain):
    def __init__(self, settings: Settings) -> None:
        super().__init__(settings)
        self.transactions: dict[str, Transaction] = {}
        self.snapshots: dict[str, Snapshot] = {}

    def transaction(self, sig: str) -> Transaction:
        if sig not in self.transactions:
            raise ApiError("TX_NOT_CONFIRMED", "Not confirmed.", 409)
        return self.transactions[sig]

    def snapshot(
        self,
        address: str,
        wallet: str | None = None,
        min_slot: int = 0,
        token: bool = False,
    ) -> Snapshot:
        value = self.snapshots[address]
        assert value.slot >= min_slot
        return value


def compiled(
    chain: SolanaChain,
    instruction: dict[str, Any],
    sig: str,
    wallet: str,
    logs: tuple[str, ...] | list[str] = (),
) -> Transaction:
    keys = list(
        dict.fromkeys(
            [wallet]
            + [a["pubkey"] for a in instruction["accounts"]]
            + [chain.program_id]
        )
    )
    return Transaction(
        sig,
        7,
        int(now().timestamp()),
        tuple(keys),
        frozenset({wallet}),
        frozenset(a["pubkey"] for a in instruction["accounts"] if a["is_writable"]),
        [
            {
                "programIdIndex": keys.index(chain.program_id),
                "accounts": [keys.index(a["pubkey"]) for a in instruction["accounts"]],
                "data": base58.b58encode(
                    base64.b64decode(instruction["data_base64"])
                ).decode(),
            }
        ],
        (),
        tuple(logs),
    )


@pytest.fixture
def environment() -> Iterator[tuple[Any, TestClient, StubChain]]:
    settings = Settings(
        database_url="sqlite:///:memory:", jwt_secret="test-secret-" * 5
    )
    chain = StubChain(settings)
    app = create_app(settings, chain)
    Base.metadata.create_all(app.state.engine)
    with TestClient(app) as client:
        yield app, client, chain


def sign_in(client: TestClient, seed: int = 3) -> tuple[str, dict[str, str]]:
    key = SigningKey(bytes([seed]) * 32)
    wallet = base58.b58encode(bytes(key.verify_key)).decode()
    challenge = client.post("/auth/challenge", json={"wallet_address": wallet}).json()
    sig = base58.b58encode(key.sign(challenge["message"].encode()).signature).decode()
    response = client.post(
        "/auth/verify",
        json={"challenge_id": challenge["challenge_id"], "signature": sig},
    )
    assert response.status_code == 200, response.text
    return wallet, {"Authorization": "Bearer " + response.json()["access_token"]}


def create_project(
    environment: tuple[Any, TestClient, StubChain],
) -> tuple[Any, TestClient, StubChain, str, dict[str, str], dict[str, Any]]:
    app, client, chain = environment
    wallet, headers = sign_in(client)
    body = {
        "name": "Forge",
        "description": "A real collaboration.",
        "funding_goal": "1000",
        "funding_deadline": int(time.time()) + 86400,
        "milestones": [{"title": "Deliver", "description": "Ship a version."}],
    }
    prepared = client.post("/projects/prepare", headers=headers, json=body).json()
    address = prepared["onchain_address"]
    chain.snapshots[address] = Snapshot(
        7,
        ProjectState(
            wallet,
            "Forge",
            1000,
            0,
            0,
            1,
            0,
            body["funding_deadline"],
            False,
            prepared["equity_mint"],
            (),
            chain.project_address(wallet, "Forge")[1],
            chain.mint_address(address)[1],
        ),
    )
    sig = signature(11)
    chain.transactions[sig] = compiled(chain, prepared["instruction"], sig, wallet)
    response = client.post(
        "/projects",
        headers=headers,
        json={**body, "onchain_address": address, "tx_signature": sig},
    )
    assert response.status_code == 201, response.text
    return app, client, chain, wallet, headers, response.json()


def contribution_logs(
    chain: SolanaChain,
    address: str,
    wallet: str,
    amount: int = 100,
    equity: int = 150,
    early: bool = True,
) -> list[str]:
    raw = (
        discriminator("event", "ContributionAdded")
        + bytes(pk(address))
        + bytes(pk(wallet))
        + bytes(chain.contribution_address(address, wallet)[0])
        + struct.pack(
            "<Q?QQQQqQ",
            amount,
            early,
            equity,
            amount,
            equity,
            amount,
            int(now().timestamp()),
            7,
        )
    )
    return [
        f"Program {chain.program_id} invoke [1]",
        "Program data: " + base64.b64encode(raw).decode(),
        f"Program {chain.program_id} success",
    ]


def confirm_deposit(
    environment: tuple[Any, TestClient, StubChain],
) -> tuple[Any, TestClient, StubChain, str, dict[str, str], dict[str, Any]]:
    app, client, chain, wallet, headers, p = create_project(environment)
    address = p["onchain_address"]
    intent = client.post(
        f"/projects/{p['id']}/contribute", headers=headers, json={"amount": "100"}
    ).json()
    assert intent["estimated_equity"] == "150"
    chain.snapshots[address] = Snapshot(
        7,
        replace(chain.snapshots[address].project, total_funded=100),
        ContributionState(
            address,
            wallet,
            100,
            100,
            150,
            0,
            chain.contribution_address(address, wallet)[1],
        ),
    )
    sig = signature(12)
    chain.transactions[sig] = compiled(
        chain,
        intent["instruction"],
        sig,
        wallet,
        contribution_logs(chain, address, wallet),
    )
    body = {"intent_id": intent["intent_id"], "tx_signature": sig}
    response = client.post(f"/projects/{p['id']}/confirm", headers=headers, json=body)
    assert response.status_code == 200, response.text
    assert response.json()["equity_awarded"] == "150"
    assert response.json()["project"]["total_funded"] == "100"
    assert (
        client.post(
            f"/projects/{p['id']}/confirm", headers=headers, json=body
        ).status_code
        == 200
    )
    return app, client, chain, wallet, headers, p


def test_auth_signature_domain_expiry_and_replay(
    environment: tuple[Any, TestClient, StubChain],
) -> None:
    app, client, _ = environment
    key = SigningKey(bytes([4]) * 32)
    wallet = base58.b58encode(bytes(key.verify_key)).decode()
    challenge = client.post("/auth/challenge", json={"wallet_address": wallet}).json()
    assert challenge["message"].startswith("localhost:3000 wants you")
    assert "URI: http://localhost:3000" in challenge["message"]
    body = {"challenge_id": challenge["challenge_id"], "signature": signature(9)}
    assert client.post("/auth/verify", json=body).status_code == 401
    body["signature"] = base58.b58encode(
        key.sign(challenge["message"].encode()).signature
    ).decode()
    first = client.post("/auth/verify", json=body)
    assert first.status_code == 200
    assert client.post("/auth/verify", json=body).status_code == 409
    assert (
        client.get(
            "/users/me",
            headers={
                "Authorization": "Bearer " + first.json()["access_token"] + "tampered"
            },
        ).status_code
        == 401
    )
    expired = client.post("/auth/challenge", json={"wallet_address": wallet}).json()
    with app.state.sessions() as db:
        db.get(AuthChallenge, expired["challenge_id"]).expires_at = now() - timedelta(
            seconds=1
        )
        db.commit()
    response = client.post(
        "/auth/verify",
        json={
            "challenge_id": expired["challenge_id"],
            "signature": base58.b58encode(
                key.sign(expired["message"].encode()).signature
            ).decode(),
        },
    )
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "CHALLENGE_EXPIRED"


def test_financial_inputs_and_auth_are_enforced(
    environment: tuple[Any, TestClient, StubChain],
) -> None:
    _, client, _, _, headers, p = create_project(environment)
    endpoint = f"/projects/{p['id']}/contribute"
    for body in (
        {"amount": "100", "equity_earned": "9999"},
        {"amount": 100},
        {"amount": "0"},
        {"amount": "-1"},
        {"amount": str(1 << 64)},
    ):
        assert client.post(endpoint, headers=headers, json=body).status_code == 422
    assert (
        client.post(endpoint, headers=headers, json={"amount": "1001"}).status_code
        == 409
    )
    assert client.post(endpoint, json={"amount": "100"}).status_code == 401
    assert client.get("/projects?page_size=100000").status_code == 422


def test_team_invitation_acceptance_and_role_management(
    environment: tuple[Any, TestClient, StubChain],
) -> None:
    _, client, _, _, creator_headers, project = create_project(environment)
    member_wallet, member_headers = sign_in(client, 8)
    endpoint = f"/projects/{project['id']}/invitations"
    invited = client.post(
        endpoint,
        headers=creator_headers,
        json={"invitee_wallet": member_wallet, "role": "contributor"},
    )
    assert invited.status_code == 201, invited.text
    invitation_id = invited.json()["id"]
    assert (
        client.post(
            endpoint,
            headers=creator_headers,
            json={"invitee_wallet": member_wallet, "role": "maintainer"},
        ).status_code
        == 409
    )
    dashboard = client.get("/users/me/dashboard", headers=member_headers).json()
    assert dashboard["invitations"][0]["id"] == invitation_id
    accepted = client.post(
        f"/invitations/{invitation_id}/accept", headers=member_headers, json={}
    )
    assert accepted.status_code == 200, accepted.text
    role = client.patch(
        f"/projects/{project['id']}/members/{member_wallet}",
        headers=creator_headers,
        json={"role": "maintainer"},
    )
    assert role.json()["role"] == "maintainer"
    detail = client.get(f"/projects/{project['id']}").json()
    assert {m["role"] for m in detail["members"]} == {"creator", "maintainer"}
    removed = client.post(
        f"/projects/{project['id']}/members/{member_wallet}/remove",
        headers=creator_headers,
        json={},
    )
    assert removed.json() == {"status": "removed"}


def test_verified_deposit_is_idempotent_and_cannot_satisfy_another_intent(
    environment: tuple[Any, TestClient, StubChain],
) -> None:
    app, client, _, _, headers, p = confirm_deposit(environment)
    with app.state.sessions() as db:
        rows = db.scalars(select(Contribution)).all()
        assert len(rows) == 1
        assert rows[0].multiplier == 150
        assert len(db.scalars(select(TransactionReceipt)).all()) == 2
    dashboard = client.get("/users/me/dashboard", headers=headers).json()
    assert dashboard["totals"]["equity_earned"] == "150"
    intent = client.post(
        f"/projects/{p['id']}/contribute", headers=headers, json={"amount": "100"}
    ).json()
    assert (
        client.post(
            f"/projects/{p['id']}/confirm",
            headers=headers,
            json={"intent_id": intent["intent_id"], "tx_signature": signature(12)},
        ).status_code
        == 409
    )


def test_incremental_claims_link_back_to_deposits(
    environment: tuple[Any, TestClient, StubChain],
) -> None:
    app, client, chain, wallet, headers, p = confirm_deposit(environment)
    address = p["onchain_address"]
    snapshot = chain.snapshots[address]
    chain.snapshots[address] = replace(
        snapshot,
        project=replace(snapshot.project, total_funded=snapshot.project.funding_goal),
    )
    intent = client.post(f"/projects/{p['id']}/claim", headers=headers, json={}).json()
    assert intent["estimated_equity"] == "150"
    snapshot = chain.snapshots[address]
    chain.snapshots[address] = replace(
        snapshot, contribution=replace(snapshot.contribution, equity_claimed=150)
    )
    raw = (
        discriminator("event", "EquityClaimed")
        + bytes(pk(address))
        + bytes(pk(wallet))
        + bytes(chain.contribution_address(address, wallet)[0])
        + bytes(chain.mint_address(address)[0])
        + bytes(chain.token_address(address, wallet))
        + struct.pack("<QQqQ", 150, 150, int(now().timestamp()), 7)
    )
    logs = [
        f"Program {chain.program_id} invoke [1]",
        "Program data: " + base64.b64encode(raw).decode(),
        f"Program {chain.program_id} success",
    ]
    sig = signature(17)
    chain.transactions[sig] = compiled(chain, intent["instruction"], sig, wallet, logs)
    response = client.post(
        f"/projects/{p['id']}/confirm",
        headers=headers,
        json={"intent_id": intent["intent_id"], "tx_signature": sig},
    )
    assert response.status_code == 200, response.text
    with app.state.sessions() as db:
        assert db.scalar(select(Contribution)).claimed
        assert db.scalar(select(EquityClaim)).amount_minted == "150"
    assert (
        client.post(f"/projects/{p['id']}/claim", headers=headers, json={}).status_code
        == 409
    )


def test_unrelated_transaction_cannot_mutate_balances(
    environment: tuple[Any, TestClient, StubChain],
) -> None:
    app, client, chain, wallet, headers, p = create_project(environment)
    intent = client.post(
        f"/projects/{p['id']}/contribute", headers=headers, json={"amount": "100"}
    ).json()
    sig = signature(13)
    chain.transactions[sig] = compiled(
        chain,
        chain.instruction("contribute", wallet, p["onchain_address"], amount="200"),
        sig,
        wallet,
    )
    response = client.post(
        f"/projects/{p['id']}/confirm",
        headers=headers,
        json={"intent_id": intent["intent_id"], "tx_signature": sig},
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "TX_DATA_MISMATCH"
    assert client.get(f"/projects/{p['id']}").json()["total_funded"] == "0"
    with app.state.sessions() as db:
        assert db.scalar(select(Contribution)) is None


def test_signers_indices_and_spoofed_logs_are_rejected(
    environment: tuple[Any, TestClient, StubChain],
) -> None:
    _, _, chain, wallet, _, p = create_project(environment)
    address = p["onchain_address"]
    instruction = chain.instruction("contribute", wallet, address, amount="100")
    tx = compiled(chain, instruction, signature(14), wallet)
    tx.instructions[0]["accounts"][1] = 999
    with pytest.raises(ApiError):
        chain.verify_instruction(tx, instruction, wallet)
    tx = compiled(chain, instruction, signature(14), wallet)
    tx.signers = frozenset()
    with pytest.raises(ApiError) as error:
        chain.verify_instruction(tx, instruction, wallet)
    assert error.value.code == "TX_SIGNER_MISMATCH"
    logs = contribution_logs(chain, address, wallet)
    logs[0] = f"Program {wallet} invoke [1]"
    logs[-1] = f"Program {wallet} success"
    tx = compiled(chain, instruction, signature(15), wallet, logs)
    with pytest.raises(ApiError) as error:
        chain.event(tx, "ContributionAdded")
    assert error.value.code == "EVENT_MISSING"


def test_wrong_owner_failed_tx_and_profile_validation(
    environment: tuple[Any, TestClient, StubChain],
) -> None:
    _, client, chain = environment
    with pytest.raises(ApiError) as error:
        chain.account_data(
            {
                "owner": "11111111111111111111111111111111",
                "executable": False,
                "data": ["", "base64"],
            },
            chain.program_id,
            "Project",
        )
    assert error.value.code == "ACCOUNT_OWNER_MISMATCH"
    real = SolanaChain(Settings(jwt_secret="test-" * 10))
    real.rpc = lambda method, _: (
        DEVNET_GENESIS
        if method == "getGenesisHash"
        else {
            "value": [
                {
                    "err": {"InstructionError": [0, "Custom"]},
                    "confirmationStatus": "confirmed",
                }
            ]
        }
    )
    try:
        with pytest.raises(ApiError) as error:
            real.transaction(signature(16))
        assert error.value.code == "TX_FAILED"
    finally:
        real.close()
    _, headers = sign_in(client)
    assert (
        client.patch(
            "/users/me",
            headers=headers,
            json={"username": "Builder", "bio": "I make things."},
        ).status_code
        == 200
    )
    assert (
        client.patch(
            "/users/me", headers=headers, json={"reputation_score": 999}
        ).status_code
        == 422
    )
    assert (
        client.patch(
            "/users/me", headers=headers, json={"avatar_url": "javascript:alert(1)"}
        ).status_code
        == 422
    )


def test_cors_and_rate_limits(environment: tuple[Any, TestClient, StubChain]) -> None:
    _, client, _ = environment
    response = client.options(
        "/auth/challenge",
        headers={
            "Origin": "https://attacker.invalid",
            "Access-Control-Request-Method": "POST",
        },
    )
    assert "access-control-allow-origin" not in response.headers
    wallet = str(pk("11111111111111111111111111111111"))
    for _ in range(10):
        assert (
            client.post("/auth/challenge", json={"wallet_address": wallet}).status_code
            == 200
        )
    assert (
        client.post("/auth/challenge", json={"wallet_address": wallet}).status_code
        == 429
    )


def test_rpc_cluster_mismatch_fails_before_reading_transactions() -> None:
    chain = SolanaChain(Settings(jwt_secret="test-" * 10))
    called: list[str] = []

    def wrong_cluster(method: str, _: list[Any]) -> str:
        called.append(method)
        return MAINNET_GENESIS

    chain.rpc = wrong_cluster
    try:
        with pytest.raises(ApiError) as error:
            chain.transaction(signature(20))
        assert error.value.code == "RPC_NETWORK_MISMATCH"
        assert called == ["getGenesisHash"]
        chain.rpc = lambda *_: DEVNET_GENESIS
        chain.verify_network()
        chain.network = "localnet"
        chain._network_verified_until = 0
        with pytest.raises(ApiError, match="wrong Solana network"):
            chain.verify_network()
    finally:
        chain.close()
