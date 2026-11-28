# Release validation

Scope: the release candidate is validated locally. GitHub publishing, devnet deployment, and Render deployment remain external rollout steps. The program address is loaded directly into a disposable local validator and does not by itself prove a devnet deployment.

## Executed checks

| Check | Result | Evidence covered |
| --- | --- | --- |
| Anchor 0.32.1 `anchor build`, Solana tools 4.1.2 | Passed | SBF artifact and canonical compiler-generated IDL |
| `cargo test --locked -p collabforge --lib` | 6 passed | Early threshold and crossing, overflow/caps, sequential payouts and remainder, claim accounting, deadlines, and serialized layout |
| `.venv/bin/pytest -q` | 10 passed, 1 skipped | Signed auth/replay/expiry, permissions and team invitations, bad transaction data and event origin, claims, refunds, CORS/rate limits, and wrong-cluster rejection; validator test skips without its opt-in RPC |
| `LOCAL_SOLANA_RPC=… .venv/bin/pytest -q` | 1 validator integration passed within the full suite | API-to-validator lifecycle against the real SBF program |
| `npm test` | 5 passed | Exact SOL arithmetic, input limits, early-rate math, bounded progress, initialization ABI against Anchor coder |
| `npm run test:integration` | 1 passed | Real SBF execution: rent preserved, exact payouts, mint authorities/supply, full-funding claims, verifier authorization, cancellation, refunds, and repeat-refund rejection |
| Demo Playwright browser suite | 2 passed | Five pages, project filters/search, disabled demo mutations, mobile width, wallet selector, no uncaught page errors |
| Live local Playwright wallet suite | 1 passed | Signed login, real project creation/funding/claim/milestone transactions, reload reauthentication, dashboard activity, no uncaught page errors |
| Theme and motion Playwright suite | 2 passed | Dark/light preference persistence, bounded hero dragging and release, scroll reveals, mobile layout, reduced motion, no uncaught page errors |
| `npm run typecheck` | Passed | Strict TypeScript, including local browser wallet fixture |
| `npm run build` | Passed | Optimized Next.js production compilation, TypeScript validation, page generation and traces |
| Fresh Alembic upgrade to `9f4a2c7d8e10` | Passed with SQLite | Full migration chain creates the deadline, refund, invitation, and membership schema |
| Alembic PostgreSQL offline SQL generation | Passed | PostgreSQL DDL compilation; not execution against Postgres |
| `scripts/dev-local.sh` | Started successfully | Fresh local ledger, migrated database, API and live frontend; API port overridden to 18000 because 8000 belongs to another service |

The deadline, cancellation, refund, collaboration-role, migration, API, program, frontend, production-build, and browser-interaction checks above passed on November 28, 2026. Earlier local startup and live-wallet checks passed on November 25, 2026. The live browser test explicitly reauthenticates after a full reload, matching the application's in-memory session design.

## Limits and remaining external checks

- The live browser test uses a Phantom-compatible disposable provider. Actual Phantom/Solflare extension approval dialogs and hardware-wallet interaction require manual testing.
- SQLite was used for API tests. Render Postgres row-lock concurrency, hosted migrations, Redis multi-worker limits, Docker execution, and Render deployment have not been exercised.
- Current production npm audit has nine moderate affected-package entries cascading from `stream-json` through `jayson` and web3.js. No high/critical production findings remained after dependency overrides. Development-only SPL Token tooling retains a `bigint-buffer` advisory. Audit is not a security review or proof of exploitability/non-exploitability.
- Rust host tests emit upstream macro `target_os=solana` check-cfg warnings. Python tests emit a Starlette/httpx deprecation warning. Node tools emit a transitive punycode deprecation warning. These did not fail the checks.
- The protocol is not independently audited. Refunds apply only to underfunded projects cancelled before milestone work or expired after their deadline. The protocol has no dispute path, relies on creator/verifier judgments, and currently issues transferable tokens. The README describes these semantics.
- Browser screenshots and disposable session logs are under `.tmp/`, which is excluded from Git. No test signing key is persisted by the browser/API integration tests.
