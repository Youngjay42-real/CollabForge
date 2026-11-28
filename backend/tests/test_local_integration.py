"""Opt-in full API-to-validator test. No external cluster or stored signing keys."""

from __future__ import annotations
import base64
import os
import time
from typing import Any
import base58
import pytest
from fastapi.testclient import TestClient
from nacl.signing import SigningKey
from solders.hash import Hash
from solders.instruction import Instruction, AccountMeta
from solders.keypair import Keypair
from solders.transaction import Transaction
from app.chain import SolanaChain, pk
from app.config import Settings
from app.main import create_app
from app.models import Base


@pytest.mark.skipif(
    not os.getenv("LOCAL_SOLANA_RPC"),
    reason="Requires disposable local validator and LOCAL_SOLANA_RPC",
)
def test_full_api_on_real_local_validator() -> None:
    settings = Settings(
        database_url="sqlite:///:memory:",
        jwt_secret="local-integration-only-" * 3,
        rpc_url=os.environ["LOCAL_SOLANA_RPC"],
        program_id="9BsR6zvVVSEcvKYgPbSwpLUJGwE6Howw6QxivN1MKYPu",
        network="localnet",
    )
    chain = SolanaChain(settings)
    assert chain.rpc("getGenesisHash", []) not in {
        "EtWTRABZaYq6iMfeYKouRu166VU2xqa1",
        "5eykt4UsFv8P8NJdTREpY1vzqKqZKvdp",
    }
    wallet = Keypair()
    address = str(wallet.pubkey())

    def confirm(signature: str) -> None:
        for _ in range(200):
            value = chain.rpc("getSignatureStatuses", [[signature]])["value"][0]
            if value and value.get("confirmationStatus") in {"confirmed", "finalized"}:
                assert value.get("err") is None, value
                return
            time.sleep(0.1)
        raise AssertionError("Local transaction did not confirm.")

    confirm(chain.rpc("requestAirdrop", [address, 1_000_000_000]))
    nonce = 0

    def send(source: dict[str, Any]) -> str:
        nonlocal nonce
        nonce += 1
        # Unique memo prevents a repeated instruction from becoming the same signed message.
        memo = Instruction(
            pk("MemoSq4gqABAXKb96qnH8TysNcWxMyWCqXgDLGmfcHr"), str(nonce).encode(), []
        )
        instruction = Instruction(
            pk(source["program_id"]),
            base64.b64decode(source["data_base64"]),
            [
                AccountMeta(pk(a["pubkey"]), a["is_signer"], a["is_writable"])
                for a in source["accounts"]
            ],
        )
        blockhash = Hash.from_string(
            chain.rpc("getLatestBlockhash", [{"commitment": "confirmed"}])["value"][
                "blockhash"
            ]
        )
        tx = Transaction.new_signed_with_payer(
            [memo, instruction], wallet.pubkey(), [wallet], blockhash
        )
        sig = chain.rpc(
            "sendTransaction",
            [
                base64.b64encode(bytes(tx)).decode(),
                {"encoding": "base64", "preflightCommitment": "confirmed"},
            ],
        )
        confirm(sig)
        return sig

    app = create_app(settings, chain)
    Base.metadata.create_all(app.state.engine)
    with TestClient(app) as client:
        challenge = client.post(
            "/auth/challenge", json={"wallet_address": address}
        ).json()
        signed = (
            SigningKey(bytes(wallet)[:32]).sign(challenge["message"].encode()).signature
        )
        login = client.post(
            "/auth/verify",
            json={
                "challenge_id": challenge["challenge_id"],
                "signature": base58.b58encode(signed).decode(),
            },
        )
        assert login.status_code == 200, login.text
        headers = {"Authorization": "Bearer " + login.json()["access_token"]}
        draft = {
            "name": "api-" + address[:16],
            "description": "Local integration",
            "funding_goal": "1000",
            "funding_deadline": int(time.time()) + 86400,
            "milestones": [{"title": f"Step {i}"} for i in range(3)],
        }
        prepared = client.post("/projects/prepare", headers=headers, json=draft).json()
        sig = send(prepared["instruction"])
        created = client.post(
            "/projects",
            headers=headers,
            json={
                **draft,
                "onchain_address": prepared["onchain_address"],
                "tx_signature": sig,
            },
        )
        assert created.status_code == 201, created.text
        project = created.json()
        project_id = project["id"]

        def action(endpoint: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
            intent = client.post(
                f"/projects/{project_id}/{endpoint}", headers=headers, json=body or {}
            )
            assert intent.status_code == 200, intent.text
            data = intent.json()
            signature = send(data["instruction"])
            response = client.post(
                f"/projects/{project_id}/confirm",
                headers=headers,
                json={"intent_id": data["intent_id"], "tx_signature": signature},
            )
            assert response.status_code == 200, response.text
            return response.json()

        early = action("contribute", {"amount": "600"})
        assert early["equity_awarded"] == "900"
        assert early["multiplier_percent"] == 150
        assert (
            client.post(
                f"/projects/{project_id}/claim", headers=headers, json={}
            ).status_code
            == 409
        )
        late = action("contribute", {"amount": "400"})
        assert late["equity_awarded"] == "400"
        assert late["multiplier_percent"] == 100
        assert action("claim")["amount"] == "1300"
        assert (
            client.post(
                f"/projects/{project_id}/claim", headers=headers, json={}
            ).status_code
            == 409
        )
        action("verifiers", {"verifiers": [str(Keypair().pubkey())]})
        action("verifiers", {"verifiers": []})
        for i in range(3):
            assert (
                action(f"milestones/{i}/complete")["project"]["milestones_completed"]
                == i + 1
            )
        detail = client.get(f"/projects/{project_id}?refresh=true").json()
        assert detail["status"] == "completed"
        assert detail["total_released"] == "1000"
        history = client.get(f"/projects/{project_id}/contributions").json()["items"]
        assert len(history) == 2
        assert all(c["claimed"] for c in history)
