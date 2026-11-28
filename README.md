# CollabForge

CollabForge is a Solana collaboration platform where teams post projects, raise SOL funding against milestone plans, and issue contribution-weighted equity tokens when the goal is met.

Creators describe an idea, set a funding goal and deadline, and break the work into milestones. Backers fund projects with SOL. Once funding succeeds, milestones unlock sequential escrow payouts to the creator, and contributors can claim equity tokens based on when they deposited.

## What you can do

| Role | Actions |
| --- | --- |
| Anyone | Explore published projects and open project pages |
| Signed-in user | Create an account, use the dashboard/profile, save project drafts, resume unfinished posts |
| Backer | Link **Pollar** and fund a project (hackathon payment path; Phantom is optional) |
| Creator | Publish a funded project on-chain, complete milestones, manage collaborators |
| Admin | Sign in at `/admin` to review users, projects, drafts, contributions, and transactions |

### Product flow

1. **Create a CollabForge account** with email and password. This unlocks the dashboard, profile, and draft posts. Pollar is not required for signup.
2. **Save a draft** while planning. You can leave and continue later from the dashboard (`Save draft & finish later`).
3. **Publish** when ready. On-chain publish uses the Anchor program; funding uses **Pollar** as the Solana payments layer for the hackathon demo.
4. **Fund a project** after linking Pollar. Browser wallets like Phantom/Solflare are optional for the demo payment path.
5. After the goal is reached, contributors claim equity and creators complete milestones to release escrow.

## Stack

| Layer | Tech |
| --- | --- |
| On-chain | Custom Anchor program: escrow, milestones, equity mint, refunds |
| API | FastAPI + SQLAlchemy + Alembic (email auth, drafts, admin, chain verification) |
| Web | Next.js + Tailwind/CSS, Pollar payments, optional Solana wallet adapter |
| Data | SQLite locally; Postgres on Render/Neon in hosted environments |

```text
programs/collabforge/   Anchor escrow + equity program
idl/                    Checked-in program interface
backend/app/            FastAPI, auth, drafts, admin, chain verification
backend/migrations/     Alembic schema
frontend/               Next.js collaboration UI
scripts/dev-local.sh    One-command local validator + API + UI
render.yaml             Render Blueprint (API, web, Postgres)
```

## Protocol rules (short)

- Project names are 1–32 UTF-8 bytes and permanent once published.
- Funding is in lamports. Early deposits (before 50% of the goal is raised) earn **1.5× equity**; later deposits earn **1×**.
- Milestones only start after full funding. Each completed milestone pays the creator an equal share of the goal; the last milestone gets the remainder.
- Underfunded projects can be cancelled by the creator (before milestones) or expired after the deadline; contributors can then refund.
- “Equity” here means a project SPL token, not corporate ownership.

Instructions: `initialize_project`, `contribute`, `complete_milestone`, `claim_equity`, `set_verifiers`, `cancel_project`, `expire_project`, `refund_contribution`.

| Artifact | Value |
| --- | --- |
| Program address | `9BsR6zvVVSEcvKYgPbSwpLUJGwE6Howw6QxivN1MKYPu` |
| Public repository | `https://github.com/Youngjay42-real/CollabForge` |
| Live demo | Set after Render deploy (frontend URL) |
| License | [MIT](LICENSE) |

## Run locally

Requirements: Node.js 22.12+, Python 3.11+ (3.12 on Render), Rust, Solana CLI/SBF 4.1.2, Anchor CLI 0.32.1. See the [Anchor installation guide](https://www.anchor-lang.com/docs/installation).

### One-command stack

```bash
# After backend/.venv, frontend npm ci, and anchor build:
bash scripts/dev-local.sh
```

Open `http://localhost:3000`. This boots a local validator, migrates SQLite, and starts the API + frontend. Create an email account, save drafts, and link Pollar when testing payments.

### API only

```bash
cd backend
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt -c requirements.lock.txt
cp .env.example .env
# Set JWT_SECRET (32+ chars), PROGRAM_ID, SOLANA_RPC_URL
alembic upgrade head
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Docs: `http://localhost:8000/docs` · Health: `http://localhost:8000/health`

### Frontend only

```bash
cd frontend
cp .env.example .env.local
npm ci
npm run dev
```

Set `NEXT_PUBLIC_API_URL`, `NEXT_PUBLIC_PROGRAM_ID`, `NEXT_PUBLIC_RPC_URL`, and `NEXT_PUBLIC_DEMO_MODE=false`. For Pollar funding, set `NEXT_PUBLIC_POLLAR_PUBLISHABLE_KEY` to a Pollar **Test mode** publishable key (never a secret key).

### Read-only UI preview

```bash
cd frontend
NEXT_PUBLIC_DEMO_MODE=true npm run dev
```

## Environment variables

### Backend (`backend/.env` or Render **collabforge-api**)

| Variable | Purpose |
| --- | --- |
| `DATABASE_URL` | SQLite or Postgres connection string |
| `JWT_SECRET` | Session signing secret (32+ characters) |
| `AUTH_DOMAIN` / `CORS_ORIGINS` | Frontend origin (hostname or full URL) |
| `PROGRAM_ID` | Deployed program address |
| `SOLANA_RPC_URL` / `SOLANA_NETWORK` | RPC + `devnet` or `localnet` |
| `ENVIRONMENT` | `development` or `production` |
| `ADMIN_EMAIL` / `ADMIN_PASSWORD` | Optional admin login for `/admin` |
| `REDIS_URL` | Optional; required before scaling API workers |

Admin credentials belong on the **API** service only. Open `/admin` on the frontend; it calls `POST /admin/login` on the backend.

### Frontend (`frontend/.env.local` or Render **collabforge-web**)

| Variable | Purpose |
| --- | --- |
| `NEXT_PUBLIC_API_URL` | Backend base URL |
| `NEXT_PUBLIC_PROGRAM_ID` | Same program ID as the API |
| `NEXT_PUBLIC_RPC_URL` | Browser-accessible Solana RPC |
| `NEXT_PUBLIC_SOLANA_NETWORK` | `devnet` or `localnet` |
| `NEXT_PUBLIC_POLLAR_PUBLISHABLE_KEY` | Pollar Test-mode publishable key |
| `NEXT_PUBLIC_DEMO_MODE` | `true` for sample-only UI |

## Admin dashboard

1. Set `ADMIN_EMAIL` and `ADMIN_PASSWORD` on the **backend**.
2. Redeploy/restart the API.
3. Visit `https://<your-frontend>/admin` and sign in.

The overview lists users, published projects, saved drafts, contributions, and recent confirmed transactions.

## Tests

```bash
cargo test --locked -p collabforge --lib
cd backend && .venv/bin/pytest -q && alembic check
cd ../frontend && npm test && npm run typecheck && npm run build
```

Optional browser checks (with the app running):

```bash
cd frontend
npx playwright install chromium
ACCOUNT_E2E=true npm run test:browser   # account creation without Pollar
LOCAL_WALLET_E2E=true npm run test:browser  # full local wallet path; needs POLLAR_E2E_STORAGE_STATE for funding
```

## Deploy

### Program (devnet)

Use your own deployment signer. Never commit keypairs.

```bash
avm install 0.32.1
solana config set --url devnet
anchor build && anchor keys sync && anchor build
python3 scripts/sync_idl.py
solana program deploy --url devnet \
  --program-id target/deploy/collabforge-keypair.json \
  target/deploy/collabforge.so
```

### App (Render)

1. Connect the GitHub repo with **New → Blueprint** using root `render.yaml`.
2. Confirm API `DATABASE_URL` (Render Postgres or your Neon URL), `JWT_SECRET`, and CORS/auth origins.
3. Set frontend `NEXT_PUBLIC_POLLAR_PUBLISHABLE_KEY`.
4. Optionally set API `ADMIN_EMAIL` / `ADMIN_PASSWORD`.
5. Confirm `/health`, account registration, draft save, Pollar funding, and `/admin`.

Empty databases migrate on API startup (`alembic upgrade head`). Prefer running migrations in deploy as well.

## API surface (high level)

| Area | Endpoints |
| --- | --- |
| Accounts | `POST /auth/register`, `POST /auth/login`, wallet challenge/verify |
| Profile / dashboard | `GET/PATCH /users/me`, `GET /users/me/dashboard` |
| Drafts | `GET/POST /projects/drafts`, `PUT/DELETE /projects/drafts/{id}` |
| Projects | list/detail, prepare/create, contribute, claim, milestones, refunds, invites |
| Admin | `POST /admin/login`, `GET /admin/overview` |

Mutations that touch indexed chain state verify confirmed transactions, instruction accounts/data, and PDA ownership before writing. Values use decimal integer strings to avoid floating-point loss.

## Validation and limits

See [VALIDATION.md](VALIDATION.md). This is a **devnet / hackathon-oriented** build, not an audited production financial protocol. Review upgrade authority, verifier trust, refund rules, and RPC policy before using real value.

## Demo talking points (~3 minutes)

1. Explore published projects.
2. Register with email/password (no Pollar yet).
3. Start a project, save a draft, leave, resume from the dashboard.
4. Link Pollar and fund a project (Payments track).
5. Show on-chain milestone escrow / equity story for the Solana track.
6. Optional: `/admin` overview of users, posts, and transactions.
