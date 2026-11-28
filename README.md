# CollabForge

Solana-native project funding, sequential milestone escrow, and contribution-weighted equity tokens. A custom Rust/Anchor program holds SOL and enforces payouts and token issuance; FastAPI stores wallet profiles and verified project activity; Next.js provides the collaboration interface. Pollar email OTP handles account onboarding and can provision a separate Solana wallet for direct transfers. Anchor project actions still require a connected Solana wallet.

**Deployment status: release candidate validated locally; GitHub, devnet, and Render rollout are in progress.** The program address below comes from the checked-in deployment keypair and has passed local-validator integration tests, but it is not a verified devnet deployment until the linked rollout is complete.

| Artifact | Value |
| --- | --- |
| Program address | `9BsR6zvVVSEcvKYgPbSwpLUJGwE6Howw6QxivN1MKYPu` |
| Final devnet program ID | `9BsR6zvVVSEcvKYgPbSwpLUJGwE6Howw6QxivN1MKYPu` — pending deployment verification |
| Public repository | `https://github.com/Youngjay42-real/collabforge` — pending first push |
| Live demo | `https://YOUR_FRONTEND.onrender.com` — placeholder |
| Demo video | **TODO: add recording URL** |
| License | [MIT](LICENSE) |

## Repository

```text
programs/collabforge/   Custom Anchor 0.32.1 escrow and equity program
idl/                   Checked-in program interface
backend/app/           FastAPI, wallet auth, chain verification, SQLAlchemy
backend/migrations/    Versioned Alembic schema with indexes and foreign keys
backend/tests/         Authentication, transaction validation, local-chain tests
frontend/app/          Next.js App Router and responsive Tailwind/CSS interface
frontend/src/          Wallet session, UI, exact integer math, transaction client
frontend/tests/        Unit, on-chain integration, and Playwright browser tests
scripts/               IDL synchronization
render.yaml            Two Render Web Services and managed Render Postgres
docker-compose.yml     Optional local Postgres and API
```

Anchor defines the account and instruction ABI. SPL Token supplies the standard token mint and associated token accounts. Solana web3.js builds wallet transactions; the frontend checks API-returned instructions before signing. The runtime browser bundle does not need Anchor; the Anchor JS coder cross-checks the ABI in tests.

## Protocol rules

- A project name is 1–32 UTF-8 bytes and unique per creator. Names and funding terms are permanent. The program supports 1–255 milestones; the application limits creation to 10.
- Funding is denominated in integer lamports, capped at the goal. The goal must be at least the milestone count and at most `u64::MAX / 2`.
- A deposit receives **150% equity when total funding immediately before the deposit is below 50% of the goal**, otherwise 100%. The whole crossing deposit gets the early rate. For a 10 SOL goal, a first 6 SOL deposit earns 9 tokens; the remaining 4 SOL earns 4 tokens. Each deposit rounds down in base units. A displayed estimate can change if another transaction lands first.
- Contributions accumulate in one PDA per project and wallet. Tokens have nine decimals, so 1 SOL at 100% earns one whole equity token. Claims mint only the unclaimed entitlement after the project reaches its goal and require a wallet transaction.
- Milestones can start only after full funding. The creator or one of up to five creator-appointed verifiers can approve the next milestone. Each payout goes to the creator: `floor(goal / milestone_count)`, with the final milestone receiving the remainder. Escrow rent remains intact.
- The project PDA controls both mint and freeze authority. Tokens are currently transferable. This reserves the authority for a future freezing/soulbound upgrade; this release has no freeze instruction and is **not** soulbound.
- Each project has an immutable funding deadline. Before any milestone completes, its creator can cancel an underfunded project; after the deadline, anyone can expire it. Contributors can then refund their recorded contribution from escrow. There is no dispute resolution or automatic assessment of work. A creator/verifier approval is a trusted judgment. “Equity” here names a project token, not a promise of corporate ownership or returns.

| Account | PDA seeds |
| --- | --- |
| Project | `"project", creator_public_key, UTF8(name)` |
| Equity mint | `"equity_mint", project_public_key` |
| Contribution | `"contribution", project_public_key, contributor_public_key` |

Instructions: `initialize_project`, `contribute`, `complete_milestone`, `claim_equity`, `set_verifiers`, `cancel_project`, `expire_project`, and `refund_contribution`. Program errors and emitted events are defined in the Rust source and IDL.

## Run locally

Requirements: Node.js 22.12+ (22 LTS recommended), Python 3.11+ (Render uses 3.12), Rust, Solana CLI/SBF tools 4.1.2, and Anchor CLI 0.32.1 for program builds. Tool versions are pinned in `Anchor.toml`. Install the toolchain using the [Anchor installation guide](https://www.anchor-lang.com/docs/installation).

### One-command local stack

After installing the backend and frontend dependencies below and running `anchor build`, start everything from the repository root:

```bash
bash scripts/dev-local.sh
```

Open `http://localhost:3000`. This starts the real program on a local validator, a migrated SQLite API, and the live frontend. Each run creates an empty, disposable chain and database in `.tmp/local-session.*`; logs stay there after shutdown. Account onboarding requires a Pollar Test-mode publishable key; without it, live actions remain gated. No deployment signer or production credentials are needed. Configure your wallet's custom RPC to `http://127.0.0.1:18899`, then fund its public address with the command printed by the script. Stop previous services on ports 3000, 8000, and 18899 first. Ctrl+C stops this script's services.

If another application uses port 8000, run `API_PORT=18000 bash scripts/dev-local.sh`. `WEB_PORT` can also be overridden. The launcher sets matching API URLs and authentication origins automatically.

### Read-only UI preview

```bash
cd frontend
npm ci
NEXT_PUBLIC_DEMO_MODE=true npm run dev
```

Open `http://localhost:3000`. All five pages are available. Sample data is visibly labeled, and mutations are disabled. This is not on-chain evidence. Stop the server before switching to live mode.

### API

From the repository root:

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt -c requirements.lock.txt
cp .env.example .env
python -c 'import secrets; print(secrets.token_urlsafe(48))'
```

Put the generated value in `.env` as `JWT_SECRET`. Set `PROGRAM_ID` and `SOLANA_RPC_URL` for your deployed devnet program, or use the local-validator instructions below. The example uses SQLite for a zero-service local start; the Render Blueprint supplies managed Postgres for deployment. Then:

```bash
alembic upgrade head
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

API docs: `http://localhost:8000/docs`; readiness: `http://localhost:8000/health`.

### Live frontend

In another terminal:

```bash
cd frontend
cp .env.example .env.local
npm ci
npm run dev
```

Set `NEXT_PUBLIC_PROGRAM_ID` to the same program as the API, `NEXT_PUBLIC_RPC_URL` to the matching cluster, `NEXT_PUBLIC_DEMO_MODE=false`, and `NEXT_PUBLIC_POLLAR_PUBLISHABLE_KEY` to a Pollar **Test mode** publishable key. In the Pollar dashboard, enable Solana and email OTP, and set wallet creation to **On demand**. Use Pollar email verification to create the account first; then connect Phantom or Solflare with a wallet on the same cluster as the app. Anchor project creation, contributions, claims, and milestone actions use that connected wallet. The separate Pollar wallet and its Send/Receive actions are for direct SOL/SPL transfers and do not fund project escrow.

Pollar Test mode uses Solana devnet. It is separate from the disposable local validator, so Pollar wallet transfers do not interact with projects on the local chain. Never expose a Pollar secret key in the frontend; this integration only needs the publishable key.

The home page uses paginated indexed data; project details poll the verified chain state every 15 seconds while visible. Transaction status messages are in-app notifications. If a signature was submitted but confirmation/indexing failed, use **Retry confirmation** to reconcile that signature without submitting another payment. Pending public transaction metadata survives a page reload in session storage; JWTs stay in memory.

The interface opens in dark mode. The header sun/moon toggle remembers your choice locally. On desktop, the hero illustration follows the cursor and its card, badges, and star can be dragged and released. Sections reveal on scroll; reduced-motion preferences disable movement, and touch scrolling remains native. Run `UI_EFFECTS_E2E=true npm run test:browser` in `frontend/` against the running app to check these interactions.

### Optional local Postgres

After creating `backend/.env` with a JWT secret:

```bash
docker compose up --build
```

This starts Postgres and runs API migrations before serving on port 8000. Run the frontend separately. The compose database credentials are only for the local instance. No Docker or hosted Postgres execution is claimed by the validation report.

## Tests and local validator

From the root, run:

```bash
cargo test --locked -p collabforge --lib
cd backend
.venv/bin/pytest -q
alembic check
cd ../frontend
npm test
npm run typecheck
npm run build
```

The API's real-validator test skips unless `LOCAL_SOLANA_RPC` is set. For the full on-chain suite, build the program and start a **disposable local** ledger in a separate terminal:

```bash
# Repository root; Anchor Version Manager (avm) must be installed.
avm install 0.32.1
anchor build
python3 scripts/sync_idl.py
solana-test-validator --reset --ledger .tmp/validator \
  --rpc-port 18899 --faucet-port 19900 --gossip-port 18898 \
  --dynamic-port-range 20000-20040 --bind-address 127.0.0.1 \
  --bpf-program 9BsR6zvVVSEcvKYgPbSwpLUJGwE6Howw6QxivN1MKYPu target/deploy/collabforge.so
```

The command uses the same program ID as the source and generated IDL. `--reset` deletes **this local ledger's** previous test state. Starting a fresh ledger avoids stale local clock estimates invalidating time-bounded intents. Once RPC is ready:

```bash
cd frontend
ANCHOR_PROVIDER_URL=http://127.0.0.1:18899 npm run test:integration
cd ../backend
LOCAL_SOLANA_RPC=http://127.0.0.1:18899 .venv/bin/pytest -q
```

Tests create ephemeral signers in memory and request SOL only from the local faucet. To use the UI with this validator, set backend `SOLANA_NETWORK=localnet`, frontend `NEXT_PUBLIC_SOLANA_NETWORK=localnet`, both RPC variables to `http://127.0.0.1:18899`, and configure the wallet for that local RPC. Restart both servers after configuration changes.

Browser tests require the read-only preview server running on port 3000:

```bash
cd frontend
npx playwright install chromium
npm run test:browser
```

To check that live project creation fails closed before Pollar is configured, run `POLLAR_ONBOARDING_E2E=true npm run test:browser` against the live frontend with `NEXT_PUBLIC_POLLAR_PUBLISHABLE_KEY` unset.

For an existing Chromium binary set `PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH`. Screenshots are written under `.tmp/`. If Chromium reports a Unix socket path length error, set `TMPDIR` to a short writable directory.

With `scripts/dev-local.sh` running instead of the demo preview, run the live wallet browser test using a valid signed-in Pollar test session saved to Playwright storage state:

```bash
cd frontend
POLLAR_E2E_STORAGE_STATE=/path/to/pollar-test-state.json LOCAL_WALLET_E2E=true npm run test:browser
```

This uses a disposable Phantom-compatible test provider, signs real transactions with an ephemeral key held in the Node test process, and exercises project creation, funding, claiming, milestone completion, and reauthentication. The storage state must contain a valid Pollar account session; it is sensitive and should not be committed. It does not test the actual Phantom extension's approval UI. Set `PLAYWRIGHT_BASE_URL` if you changed `WEB_PORT`.

## Deploy the program to devnet

Use your own locally configured deployment signer. Never paste a private key into the application or commit a keypair. Deployment uses devnet SOL for fees and rent. Keep the generated program keypair and upgrade-authority signer secure for future upgrades.

Run from the repository root:

```bash
avm install 0.32.1
solana config set --url devnet
solana address
solana balance
# Optional devnet faucet request; limits may require waiting or another faucet.
solana airdrop 2

anchor build
# Updates declare_id! and Anchor.toml to target/deploy/collabforge-keypair.json.
anchor keys sync
anchor build
python3 scripts/sync_idl.py

solana program deploy --url devnet \
  --program-id target/deploy/collabforge-keypair.json \
  target/deploy/collabforge.so

# Public address only; never print the keypair file.
solana address -k target/deploy/collabforge-keypair.json
solana program show --url devnet YOUR_PROGRAM_ID
```

If the balance is insufficient, obtain additional devnet SOL and retry. Confirm the returned address at `https://explorer.solana.com/address/YOUR_PROGRAM_ID?cluster=devnet`. Record that final address in the table above, `backend/.env`, `frontend/.env.local`, and Render. Commit the synchronized source and IDL, not `target/` or keypair files. Check that every program ID agrees before deploying the app. Changing a public frontend environment variable requires rebuilding Next.js.

## Push a public GitHub repository

Create an empty public repository named `collabforge` in GitHub, then run from this directory:

```bash
git init
git add .
git status --short
# Inspect staged files: .env, keypairs, target, local databases must be absent.
git commit -m "Build CollabForge collaboration protocol and application"
git branch -M main
git remote add origin https://github.com/Youngjay42-real/collabforge.git
git push -u origin main
```

The repository root must contain `render.yaml`. GitHub Actions checks the API, frontend production build, and Rust unit tests. Validator and browser tests are separate opt-in local checks.

## Deploy on Render

1. In Render, select **New → Blueprint** and connect the public repository. Use the root `render.yaml`. It provisions two **Starter Web Services** and a managed Postgres database in Frankfurt. These are paid resources. The API runs migrations through `preDeployCommand` and uses one worker.
2. The Blueprint generates `JWT_SECRET` and wires the database and service URLs with Render references. Set the Pollar Test-mode publishable key when prompted; it is public browser configuration, not a Pollar secret key.

| Service | Variable | Value |
| --- | --- | --- |
| API | `DATABASE_URL` | Render-managed Postgres connection, supplied automatically |
| API | `JWT_SECRET` | Render-generated secret; never expose to frontend |
| API | `AUTH_DOMAIN` | Frontend `RENDER_EXTERNAL_URL`, supplied automatically |
| API | `CORS_ORIGINS` | Frontend `RENDER_EXTERNAL_URL`, supplied automatically |
| API | `PROGRAM_ID` | Verified deployed devnet program ID |
| API | `SOLANA_RPC_URL` | Devnet RPC URL; public default supplied |
| API | `SOLANA_NETWORK` | `devnet` |
| API | `ENVIRONMENT` | `production` |
| Frontend | `NEXT_PUBLIC_API_URL` | API `RENDER_EXTERNAL_URL`, supplied automatically |
| Frontend | `NEXT_PUBLIC_PROGRAM_ID` | Same deployed ID |
| Frontend | `NEXT_PUBLIC_RPC_URL` | Browser-accessible devnet RPC URL |
| Frontend | `NEXT_PUBLIC_POLLAR_PUBLISHABLE_KEY` | Pollar Test-mode publishable key |
| Frontend | `NEXT_PUBLIC_SOLANA_NETWORK` | `devnet` |
| Frontend | `NEXT_PUBLIC_DEMO_MODE` | `false` |

3. Confirm the API migration succeeds, `/health` reports the expected ID, and the frontend can list projects. Create a small devnet project and test funding, claims, milestones, cancellation, and refunds with test wallets. Verify signatures and mint supply in Explorer before replacing the live-demo placeholder.
4. Push subsequent changes to GitHub; the Blueprint waits for CI checks to pass before automatic deployment. Review migrations before each release. Configure backups and operational monitoring appropriate to the deployment. Add `REDIS_URL` and shared Redis rate limiting **before** increasing API worker count or replicas.

All `NEXT_PUBLIC_*` values are public browser configuration. Use an origin-restricted public RPC credential there; never put a private server credential in a frontend variable. The public Solana endpoint may throttle requests; the UI exposes failures and permits retry.

## API and verification model

`POST /auth/challenge` issues a five-minute, one-use, domain/network/wallet-bound challenge. `POST /auth/verify` verifies the Ed25519 signature and issues a short-lived JWT. Mutations require that JWT; the backend never holds a wallet signing key.

| Endpoint | Purpose |
| --- | --- |
| `GET /projects`, `GET /projects/{id}` | Paginated projects and detail; `?refresh=true` verifies current chain state |
| `POST /projects/prepare`, `POST /projects` | Build initialization; register metadata only after verified initialization |
| `POST /projects/{id}/contribute` | Return a 15-minute intent and unsigned instruction |
| `POST /projects/{id}/milestones/{index}/complete` | Build the next authorized milestone instruction |
| `POST /projects/{id}/claim`, `POST /projects/{id}/verifiers` | Build claims or creator-authorized verifier updates |
| `POST /projects/{id}/cancel`, `POST /projects/{id}/expire`, `POST /projects/{id}/refund` | Build cancellation, expiry, and contributor refund instructions |
| `POST /projects/{id}/invitations`, `POST /invitations/{id}/accept`, `POST /invitations/{id}/decline` | Invite contributors or maintainers and answer invitations |
| `PATCH /projects/{id}/members/{wallet}`, `POST /projects/{id}/members/{wallet}/remove` | Creator-managed off-chain collaboration roles |
| `POST /projects/{id}/confirm` | Verify and index the submitted signature idempotently |
| `GET /projects/{id}/contributions` | Paginated verified deposit history |
| `GET/PATCH /users/me`, `GET /users/me/dashboard` | Wallet profile and personal activity |

The API verifies confirmed transactions, signer privileges, exact instruction data/accounts, program-owned PDA state, mint authorities, event origin, and accounting invariants. It rejects failed transactions, substituted accounts, spoofed event logs, and reused signatures. Values travel as decimal integer strings to avoid JavaScript floating-point loss. Postgres row locks serialize project updates; unique constraints backstop replay protection. Confirmations can be retried after intent expiry if the transaction executed during its allowed time window.

This is an application-driven index, not a complete chain indexer. Direct transactions outside this UI may change aggregate chain state without adding indexed deposit history. Only transactions confirmed through application intents appear in that history. The API accepts legacy/v0 transaction responses; unsupported future formats fail explicitly. Reputation defaults to zero; there is no fabricated reputation or automatic work-quality score.

## Validation and release limits

See [VALIDATION.md](VALIDATION.md) for executed checks and remaining deployment boundaries. This is a devnet-oriented implementation, not an independently audited financial protocol. Production deployment configuration does not establish production readiness. Review upgrade authority, verifier trust, cancellation/refund constraints, RPC finality policy, and dependency findings before using assets of value.

`npm audit --omit=dev` currently reports nine moderate affected-package entries cascading from `stream-json` through `jayson`/web3.js; no high or critical production entries remain. The affected streaming JSON module is a transitive Node dependency, not functionality used directly by this app. This is not a claim of proven non-reachability. A forced major override breaks the upstream import API, so it is not applied. Full development dependencies also include the SPL Token test SDK's `bigint-buffer` advisory. Review `npm audit` after dependency updates and rerun transaction tests. See [stream-json advisory](https://github.com/advisories/GHSA-mjw6-4jj6-33hc).

## Demo video script — 2 minutes 45 seconds

Prepare a devnet creator wallet, a second contributor wallet, and a 0.01 SOL goal with two milestones. Fund both wallets for transaction fees and account rent before recording. Use live mode and show real Explorer signatures; label any UI-only preview explicitly.

- **0:00–0:20:** “CollabForge lets a team pool SOL, release funding through sequential milestones, and issue contribution-weighted tokens.” Show Explore and the connected devnet wallet.
- **0:20–0:45:** Create a named project with two milestones. Approve the wallet transaction and open its project account in Explorer.
- **0:45–1:10:** Contribute 0.006 SOL. Explain that pre-deposit funding was below half, so the whole deposit earns 0.009 equity tokens. Claim them and show the confirmed signature.
- **1:10–1:35:** Use the second wallet to contribute the remaining 0.004 SOL. Explain the 1× rate and claim 0.004 tokens.
- **1:35–2:10:** Switch to the creator. Complete milestones in order, showing each 0.005 SOL payout and the changing progress. Mention optional appointed verifiers.
- **2:10–2:30:** Show Dashboard contribution history and Profile. Explain signed wallet login and server verification before indexing.
- **2:30–2:45:** Show the public repository, devnet program address, and live URL. State that tokens are transferable, approvals are trusted, and underfunded cancelled or expired projects support contributor refunds.
