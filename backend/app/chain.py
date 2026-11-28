from __future__ import annotations
import base64
import hashlib
import re
import struct
import time
from dataclasses import dataclass
from typing import Any
import base58
import httpx
from solders.pubkey import Pubkey
from .config import Settings
from .errors import ApiError, require

SYSTEM = "11111111111111111111111111111111"
TOKEN = "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA"
ASSOCIATED = "ATokenGPvbdGVxr1b2hvZbsiqW5xWH25efTNsLJA8knL"
RENT = "SysvarRent111111111111111111111111111111111"
DEVNET_GENESIS = "EtWTRABZaYq6iMfeYKouRu166VU2xqa1"
MAINNET_GENESIS = "5eykt4UsFv8P8NJdTREpY1vzqKqZKvdp"


def discriminator(namespace: str, name: str) -> bytes:
    return hashlib.sha256(f"{namespace}:{name}".encode()).digest()[:8]


def pk(value: str) -> Pubkey:
    return Pubkey.from_string(value)


class Reader:
    def __init__(self, data: bytes) -> None:
        self.data, self.offset = data, 0

    def read(self, size: int) -> bytes:
        require(
            size >= 0 and self.offset + size <= len(self.data),
            "INVALID_ACCOUNT",
            "Chain data is truncated.",
        )
        value = self.data[self.offset : self.offset + size]
        self.offset += size
        return value

    def unpack(self, fmt: str) -> int:
        return struct.unpack(fmt, self.read(struct.calcsize(fmt)))[0]

    def u8(self) -> int:
        return self.unpack("<B")

    def u32(self) -> int:
        return self.unpack("<I")

    def u64(self) -> int:
        return self.unpack("<Q")

    def i64(self) -> int:
        return self.unpack("<q")

    def public_key(self) -> str:
        return str(Pubkey.from_bytes(self.read(32)))

    def string(self, maximum: int) -> str:
        size = self.u32()
        require(size <= maximum, "INVALID_ACCOUNT", "Chain string too long.")
        try:
            return self.read(size).decode()
        except UnicodeDecodeError as exc:
            raise ApiError("INVALID_ACCOUNT", "Invalid chain string.") from exc

    def finish(self, padding: bool = False) -> None:
        rest = self.data[self.offset :]
        require(
            not rest or (padding and not any(rest)),
            "INVALID_ACCOUNT",
            "Unexpected trailing chain data.",
        )


@dataclass(frozen=True)
class ProjectState:
    creator: str
    name: str
    funding_goal: int
    total_funded: int
    total_released: int
    milestone_count: int
    completed_milestones: int
    funding_deadline: int
    cancelled: bool
    equity_mint: str
    verifiers: tuple[str, ...]
    bump: int
    mint_bump: int


@dataclass(frozen=True)
class ContributionState:
    project: str
    contributor: str
    amount: int
    early_amount: int
    equity_earned: int
    equity_claimed: int
    bump: int


@dataclass(frozen=True)
class Snapshot:
    slot: int
    project: ProjectState
    contribution: ContributionState | None = None


@dataclass
class Transaction:
    signature: str
    slot: int
    block_time: int
    account_keys: tuple[str, ...]
    signers: frozenset[str]
    writable: frozenset[str]
    instructions: list[dict[str, Any]]
    inner_programs: tuple[str, ...]
    logs: tuple[str, ...]


class SolanaChain:
    def __init__(self, settings: Settings) -> None:
        self.program_id, self.program = settings.program_id, pk(settings.program_id)
        self.client = httpx.Client(timeout=15)
        self.rpc_url = settings.rpc_url
        self.network = settings.network
        self._network_verified_until = 0.0

    def close(self) -> None:
        self.client.close()

    def verify_network(self) -> None:
        if time.monotonic() < self._network_verified_until:
            return
        genesis = self.rpc("getGenesisHash", [])
        valid = (
            genesis == DEVNET_GENESIS
            if self.network == "devnet"
            else isinstance(genesis, str)
            and genesis not in {DEVNET_GENESIS, MAINNET_GENESIS}
        )
        require(
            valid, "RPC_NETWORK_MISMATCH", "RPC is on the wrong Solana network.", 503
        )
        self._network_verified_until = time.monotonic() + 60

    def rpc(self, method: str, params: list[Any]) -> Any:
        try:
            response = self.client.post(
                self.rpc_url,
                json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params},
            )
            response.raise_for_status()
            result = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise ApiError(
                "RPC_UNAVAILABLE", "Solana RPC unavailable. Retry shortly.", 502
            ) from exc
        if result.get("error") is not None:
            raise ApiError(
                "RPC_ERROR", "Solana RPC could not complete this request.", 502
            )
        return result.get("result")

    def project_address(self, creator: str, name: str) -> tuple[Pubkey, int]:
        return Pubkey.find_program_address(
            [b"project", bytes(pk(creator)), name.encode()], self.program
        )

    def mint_address(self, project: str) -> tuple[Pubkey, int]:
        return Pubkey.find_program_address(
            [b"equity_mint", bytes(pk(project))], self.program
        )

    def contribution_address(
        self, project: str, contributor: str
    ) -> tuple[Pubkey, int]:
        return Pubkey.find_program_address(
            [b"contribution", bytes(pk(project)), bytes(pk(contributor))], self.program
        )

    def token_address(self, project: str, contributor: str) -> Pubkey:
        return Pubkey.find_program_address(
            [
                bytes(pk(contributor)),
                bytes(pk(TOKEN)),
                bytes(self.mint_address(project)[0]),
            ],
            pk(ASSOCIATED),
        )[0]

    def instruction(
        self, kind: str, wallet: str, project: str, **values: Any
    ) -> dict[str, Any]:
        mint = str(self.mint_address(project)[0])
        contribution = str(self.contribution_address(project, wallet)[0])
        if kind == "initialize_project":
            name = values["name"].encode()
            data = (
                struct.pack("<I", len(name))
                + name
                + struct.pack(
                    "<QBq",
                    int(values["funding_goal"]),
                    values["milestone_count"],
                    int(values["funding_deadline"]),
                )
            )
            accounts = [
                (wallet, True, True),
                (project, False, True),
                (mint, False, True),
                (TOKEN, False, False),
                (SYSTEM, False, False),
                (RENT, False, False),
            ]
        elif kind == "contribute":
            data = struct.pack("<Q", int(values["amount"]))
            accounts = [
                (wallet, True, True),
                (project, False, True),
                (contribution, False, True),
                (SYSTEM, False, False),
            ]
        elif kind == "complete_milestone":
            data = struct.pack("<B", values["milestone_index"])
            accounts = [
                (wallet, True, False),
                (project, False, True),
                (values["creator"], False, True),
            ]
        elif kind == "claim_equity":
            data = b""
            accounts = [
                (wallet, True, True),
                (project, False, False),
                (contribution, False, True),
                (mint, False, True),
                (str(self.token_address(project, wallet)), False, True),
                (TOKEN, False, False),
                (ASSOCIATED, False, False),
                (SYSTEM, False, False),
            ]
        elif kind == "set_verifiers":
            data = struct.pack("<I", len(values["verifiers"])) + b"".join(
                bytes(pk(v)) for v in values["verifiers"]
            )
            accounts = [(wallet, True, False), (project, False, True)]
        elif kind == "cancel_project":
            data = b""
            accounts = [(wallet, True, False), (project, False, True)]
        elif kind == "expire_project":
            data = b""
            accounts = [(wallet, True, False), (project, False, True)]
        elif kind == "refund_contribution":
            data = b""
            accounts = [
                (wallet, True, True),
                (project, False, True),
                (contribution, False, True),
            ]
        else:
            raise ApiError("INVALID_ACTION", "Unknown action.")
        return {
            "program_id": self.program_id,
            "accounts": [
                {"pubkey": key, "is_signer": s, "is_writable": w}
                for key, s, w in accounts
            ],
            "data_base64": base64.b64encode(
                discriminator("global", kind) + data
            ).decode(),
        }

    def transaction(self, signature: str) -> Transaction:
        self.verify_network()
        try:
            require(
                len(base58.b58decode(signature)) == 64,
                "INVALID_SIGNATURE",
                "Invalid transaction signature.",
            )
        except ValueError as exc:
            raise ApiError(
                "INVALID_SIGNATURE", "Invalid transaction signature."
            ) from exc
        statuses = self.rpc(
            "getSignatureStatuses", [[signature], {"searchTransactionHistory": True}]
        )
        status = statuses["value"][0] if statuses and statuses.get("value") else None
        require(
            status is not None,
            "TX_NOT_CONFIRMED",
            "Transaction has not been confirmed.",
            409,
        )
        require(status.get("err") is None, "TX_FAILED", "Transaction failed on chain.")
        require(
            status.get("confirmationStatus") in {"confirmed", "finalized"},
            "TX_NOT_CONFIRMED",
            "Wait for confirmation.",
            409,
        )
        result = self.rpc(
            "getTransaction",
            [
                signature,
                {
                    "encoding": "json",
                    "commitment": "confirmed",
                    "maxSupportedTransactionVersion": 1,
                },
            ],
        )
        require(
            result is not None,
            "TX_NOT_AVAILABLE",
            "Confirmed transaction is not yet available.",
            409,
        )
        # Legacy and v0 are produced by this app. Fail closed on a future wire schema.
        require(
            result.get("version", "legacy") in ("legacy", 0),
            "UNSUPPORTED_TRANSACTION_VERSION",
            "Use a legacy or v0 transaction for this API.",
        )
        try:
            meta = result["meta"]
            message = result["transaction"]["message"]
            require(
                meta is not None and meta.get("err") is None,
                "TX_FAILED",
                "Transaction failed on chain.",
            )
            require(
                result["transaction"]["signatures"][0] == signature,
                "INVALID_TRANSACTION",
                "RPC returned an unrelated transaction.",
            )
            require(
                isinstance(result.get("blockTime"), int),
                "TX_TIME_UNAVAILABLE",
                "Transaction timestamp unavailable.",
                409,
            )
            static = tuple(message["accountKeys"])
            header = message["header"]
            require(
                all(isinstance(k, str) for k in static),
                "INVALID_TRANSACTION",
                "Invalid account keys.",
            )
            signed, ros, rou = (
                header["numRequiredSignatures"],
                header["numReadonlySignedAccounts"],
                header["numReadonlyUnsignedAccounts"],
            )
            require(
                0 <= ros <= signed <= len(static) and 0 <= rou <= len(static) - signed,
                "INVALID_TRANSACTION",
                "Invalid header.",
            )
            loaded = meta.get("loadedAddresses") or {}
            lw = tuple(loaded.get("writable", []))
            keys = static + lw + tuple(loaded.get("readonly", []))
            writable = (
                set(static[: signed - ros])
                | set(static[signed : len(static) - rou])
                | set(lw)
            )
            inner = []
            for group in meta.get("innerInstructions") or []:
                for ix in group["instructions"]:
                    i = ix["programIdIndex"]
                    require(
                        isinstance(i, int) and 0 <= i < len(keys),
                        "INVALID_TRANSACTION",
                        "Invalid inner index.",
                    )
                    inner.append(keys[i])
            return Transaction(
                signature,
                result["slot"],
                result["blockTime"],
                keys,
                frozenset(static[:signed]),
                frozenset(writable),
                message["instructions"],
                tuple(inner),
                tuple(meta.get("logMessages") or []),
            )
        except (KeyError, IndexError, TypeError) as exc:
            raise ApiError("INVALID_TRANSACTION", "Malformed RPC transaction.") from exc

    def verify_instruction(
        self, transaction: Transaction, expected: dict[str, Any], actor: str
    ) -> None:
        matches = []
        for ix in transaction.instructions:
            i = ix.get("programIdIndex")
            require(
                isinstance(i, int) and 0 <= i < len(transaction.account_keys),
                "INVALID_TRANSACTION",
                "Invalid program index.",
            )
            if transaction.account_keys[i] == self.program_id:
                matches.append(ix)
        require(
            len(matches) == 1 and self.program_id not in transaction.inner_programs,
            "UNRELATED_TRANSACTION",
            "Expected exactly one direct CollabForge instruction.",
        )
        ix = matches[0]
        indices = ix.get("accounts", [])
        require(
            all(
                isinstance(i, int) and 0 <= i < len(transaction.account_keys)
                for i in indices
            ),
            "INVALID_TRANSACTION",
            "Invalid account index.",
        )
        require(
            [transaction.account_keys[i] for i in indices]
            == [a["pubkey"] for a in expected["accounts"]],
            "TX_ACCOUNTS_MISMATCH",
            "Transaction accounts do not match.",
        )
        require(
            actor in transaction.signers,
            "TX_SIGNER_MISMATCH",
            "Authenticated wallet did not sign.",
        )
        for a in expected["accounts"]:
            require(
                not a["is_signer"] or a["pubkey"] in transaction.signers,
                "TX_SIGNER_MISMATCH",
                "Required signer missing.",
            )
            require(
                not a["is_writable"] or a["pubkey"] in transaction.writable,
                "TX_ACCOUNTS_MISMATCH",
                "Required writable account missing.",
            )
        try:
            data = base58.b58decode(ix["data"])
        except (KeyError, ValueError) as exc:
            raise ApiError("INVALID_TRANSACTION", "Invalid instruction data.") from exc
        require(
            data == base64.b64decode(expected["data_base64"]),
            "TX_DATA_MISMATCH",
            "Transaction data does not match.",
        )

    def account_data(
        self, account: dict[str, Any] | None, owner: str, name: str | None = None
    ) -> bytes:
        require(
            account is not None, "ACCOUNT_NOT_FOUND", "Required chain account missing."
        )
        require(
            account.get("owner") == owner and account.get("executable") is False,
            "ACCOUNT_OWNER_MISMATCH",
            "Unexpected account owner.",
        )
        try:
            require(
                account["data"][1] == "base64",
                "INVALID_ACCOUNT",
                "Unexpected encoding.",
            )
            raw = base64.b64decode(account["data"][0], validate=True)
        except (ValueError, KeyError, TypeError, IndexError) as exc:
            raise ApiError("INVALID_ACCOUNT", "Malformed account data.") from exc
        if name:
            require(
                raw[:8] == discriminator("account", name),
                "ACCOUNT_TYPE_MISMATCH",
                "Unexpected account discriminator.",
            )
            raw = raw[8:]
        return raw

    def snapshot(
        self,
        project: str,
        wallet: str | None = None,
        min_slot: int = 0,
        token: bool = False,
    ) -> Snapshot:
        self.verify_network()
        mint, mint_bump = self.mint_address(project)
        keys = [project, str(mint)]
        if wallet:
            keys.append(str(self.contribution_address(project, wallet)[0]))
        if token:
            require(wallet is not None, "INVALID_ACTION", "Token owner required.")
            keys.append(str(self.token_address(project, wallet)))
        result = self.rpc(
            "getMultipleAccounts",
            [
                keys,
                {
                    "encoding": "base64",
                    "commitment": "confirmed",
                    "minContextSlot": min_slot,
                },
            ],
        )
        require(
            result and result.get("context", {}).get("slot", -1) >= min_slot,
            "STALE_RPC",
            "RPC state is behind. Retry shortly.",
            409,
        )
        accounts = result.get("value", [])
        require(
            len(accounts) == len(keys), "INVALID_ACCOUNT", "Incomplete account result."
        )
        raw = self.account_data(accounts[0], self.program_id, "Project")
        require(len(raw) == 301, "INVALID_ACCOUNT", "Wrong project allocation.")
        r = Reader(raw)
        creator, name = r.public_key(), r.string(32)
        goal, funded, released = r.u64(), r.u64(), r.u64()
        count, completed = r.u8(), r.u8()
        funding_deadline = r.i64()
        cancelled_raw = r.u8()
        require(cancelled_raw in (0, 1), "INVALID_ACCOUNT", "Invalid project status.")
        cancelled = bool(cancelled_raw)
        actual_mint = r.public_key()
        n = r.u32()
        require(n <= 5, "INVALID_ACCOUNT", "Too many verifiers.")
        verifiers = tuple(r.public_key() for _ in range(n))
        bump, actual_mint_bump = r.u8(), r.u8()
        # Anchor may leave old bytes after a shortened Vec; the fixed allocation's tail is not state.
        derived, derived_bump = self.project_address(creator, name)
        require(
            str(derived) == project
            and bump == derived_bump
            and actual_mint == str(mint)
            and actual_mint_bump == mint_bump,
            "PDA_MISMATCH",
            "Project seeds do not match.",
        )
        require(
            0 < goal <= ((1 << 64) - 1) // 2
            and 1 <= count <= 255
            and goal >= count
            and 0 <= completed <= count
            and released <= funded <= goal
            and len(set(verifiers)) == len(verifiers)
            and (completed == 0 or funded == goal),
            "INVALID_ACCOUNT",
            "Inconsistent project state.",
        )
        expected_release = goal if completed == count else goal // count * completed
        require(
            released == expected_release
            and accounts[0].get("lamports", 0) >= funded - released,
            "INVALID_ACCOUNT",
            "Inconsistent escrow.",
        )
        raw = self.account_data(accounts[1], TOKEN)
        require(
            len(raw) == 82
            and raw[44] == 9
            and raw[45] == 1
            and int.from_bytes(raw[:4], "little") == 1
            and raw[4:36] == bytes(pk(project))
            and int.from_bytes(raw[46:50], "little") == 1
            and raw[50:82] == bytes(pk(project)),
            "INVALID_MINT",
            "Invalid mint authorities.",
        )
        state = ProjectState(
            creator,
            name,
            goal,
            funded,
            released,
            count,
            completed,
            funding_deadline,
            cancelled,
            actual_mint,
            verifiers,
            bump,
            actual_mint_bump,
        )
        contribution = None
        if wallet and accounts[2] is not None:
            raw = self.account_data(accounts[2], self.program_id, "Contribution")
            require(len(raw) == 97, "INVALID_ACCOUNT", "Wrong contribution allocation.")
            r = Reader(raw)
            contribution = ContributionState(
                r.public_key(),
                r.public_key(),
                r.u64(),
                r.u64(),
                r.u64(),
                r.u64(),
                r.u8(),
            )
            r.finish()
            c = contribution
            require(
                c.project == project
                and c.contributor == wallet
                and c.bump == self.contribution_address(project, wallet)[1]
                and c.early_amount <= c.amount
                and c.amount <= c.equity_earned <= c.amount + c.early_amount // 2
                and c.equity_claimed <= c.equity_earned,
                "INVALID_ACCOUNT",
                "Inconsistent contribution.",
            )
        if token:
            raw = self.account_data(accounts[-1], TOKEN)
            require(
                len(raw) == 165
                and raw[:32] == bytes(mint)
                and raw[32:64] == bytes(pk(wallet))
                and raw[108] in (1, 2),
                "INVALID_TOKEN_ACCOUNT",
                "Invalid equity token account.",
            )
        return Snapshot(result["context"]["slot"], state, contribution)

    def event(self, transaction: Transaction, name: str) -> dict[str, Any]:
        invoke = re.compile(r"^Program ([1-9A-HJ-NP-Za-km-z]+) invoke \[(\d+)\]$")
        finish = re.compile(r"^Program ([1-9A-HJ-NP-Za-km-z]+) (?:success|failed:.*)$")
        stack = []
        found = []
        wanted = discriminator("event", name)
        for line in transaction.logs:
            match = invoke.match(line)
            if match:
                require(
                    int(match.group(2)) == len(stack) + 1,
                    "INVALID_LOGS",
                    "Invalid invocation depth.",
                )
                stack.append(match.group(1))
                continue
            match = finish.match(line)
            if match:
                require(
                    stack and stack[-1] == match.group(1),
                    "INVALID_LOGS",
                    "Invalid log stack.",
                )
                stack.pop()
                continue
            if not (
                stack
                and stack[-1] == self.program_id
                and line.startswith("Program data: ")
            ):
                continue
            try:
                raw = base64.b64decode(line[14:], validate=True)
            except ValueError:
                continue
            if raw[:8] == wanted:
                found.append(raw[8:])
        require(
            len(found) == 1 and not stack,
            "EVENT_MISSING",
            "Expected a complete authenticated program event.",
        )
        r = Reader(found[0])
        result = {"project": r.public_key()}
        if name in {"ContributionAdded", "EquityClaimed", "ContributionRefunded"}:
            result["contributor"] = r.public_key()
            result["contribution"] = r.public_key()
        if name == "ContributionAdded":
            result["amount"] = r.u64()
            early = r.u8()
            require(early in (0, 1), "INVALID_EVENT", "Invalid multiplier flag.")
            result["is_early"] = bool(early)
            for key in (
                "equity_awarded",
                "contributor_amount",
                "contributor_equity_earned",
                "total_funded",
            ):
                result[key] = r.u64()
        elif name == "EquityClaimed":
            result["equity_mint"], result["token_account"] = (
                r.public_key(),
                r.public_key(),
            )
            result["amount"], result["total_claimed"] = r.u64(), r.u64()
        elif name == "ContributionRefunded":
            result["amount"], result["total_funded"] = r.u64(), r.u64()
        elif name in {"ProjectCancelled", "ProjectExpired"}:
            result["authority"] = r.public_key()
        else:
            raise ApiError("INVALID_EVENT", "Unsupported event.")
        result["timestamp"], result["slot"] = r.i64(), r.u64()
        r.finish()
        require(
            result["slot"] == transaction.slot, "INVALID_EVENT", "Event slot mismatch."
        )
        return result

    def validate_event(
        self,
        event: dict[str, Any],
        project: str,
        wallet: str,
        snapshot: Snapshot,
        amount: int | None = None,
    ) -> None:
        c = snapshot.contribution
        require(
            c is not None
            and event["project"] == project
            and event["contributor"] == wallet
            and event["contribution"]
            == str(self.contribution_address(project, wallet)[0]),
            "INVALID_EVENT",
            "Event account identities mismatch.",
        )
        if amount is not None:
            previous = event["total_funded"] - event["amount"]
            require(
                event["amount"] == amount
                and previous >= 0
                and event["is_early"] == (previous * 2 < snapshot.project.funding_goal)
                and event["equity_awarded"]
                == amount * (150 if event["is_early"] else 100) // 100
                and amount <= event["contributor_amount"] <= c.amount
                and event["equity_awarded"]
                <= event["contributor_equity_earned"]
                <= c.equity_earned
                and event["total_funded"] <= snapshot.project.total_funded,
                "INVALID_EVENT",
                "Contribution event values mismatch.",
            )
        elif "equity_mint" in event:
            require(
                event["equity_mint"] == snapshot.project.equity_mint
                and event["token_account"] == str(self.token_address(project, wallet))
                and 0 < event["amount"] <= event["total_claimed"] <= c.equity_claimed,
                "INVALID_EVENT",
                "Claim event values mismatch.",
            )
        else:
            require(
                event["amount"] > 0
                and event["total_funded"] == snapshot.project.total_funded
                and c.amount == 0
                and c.equity_earned == 0,
                "INVALID_EVENT",
                "Refund event values mismatch.",
            )
