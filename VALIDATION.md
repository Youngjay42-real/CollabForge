# Local validation

Scope: local testing only. No devnet, Neon, GitHub publishing, or Render deployment was performed, per the user's instruction. The development program address is loaded directly into a disposable local validator; it is not evidence of a devnet deployment.

## Executed checks

| Check | Result | Evidence covered |
| --- | --- | --- |
| Anchor 0.32.1 `anchor build`, Solana tools 4.1.2 | Passed | SBF artifact and canonical compiler-generated IDL |
| `cargo test --locked -p collabforge --lib` | 6 passed | Early threshold and crossing, overflow/caps, sequential payouts and remainder, claim accounting, serialized layout and names |
| `LOCAL_SOLANA_RPC=… .venv/bin/pytest -q` | 10 passed | Signed auth/replay/expiry, permissions, bad transaction data and event origin, claims, CORS/rate limits, wrong-cluster rejection, full API-to-validator lifecycle |
| `npm test` | 5 passed | Exact SOL arithmetic, input limits, early-rate math, bounded progress, initialization ABI against Anchor coder |
| `npm run test:integration` | 1 passed | Real SBF execution: rent preserved, exact payouts, mint authorities/supply, early/late deposits, repeat claim rejection, verifier authorization and milestone ordering |
| Demo Playwright browser suite | 2 passed | Five pages, project filters/search, disabled demo mutations, mobile width, wallet selector, no uncaught page errors |
| Live local Playwright wallet suite | 1 passed | Signed login, real project creation/funding/claim/milestone transactions, reload reauthentication, dashboard activity, no uncaught page errors |
| Theme and motion Playwright suite | 2 passed | Dark/light preference persistence, bounded hero dragging and release, scroll reveals, mobile layout, reduced motion, no uncaught page errors |
| `npm run typecheck` | Passed | Strict TypeScript, including local browser wallet fixture |
| `npm run build` | Passed | Optimized Next.js production compilation, TypeScript validation, page generation and traces |
| Alembic upgrade and `alembic check` | Passed with SQLite | Frozen migration matches models |
| Alembic PostgreSQL offline SQL generation | Passed | PostgreSQL DDL compilation; not execution against Postgres |
| `scripts/dev-local.sh` | Started successfully | Fresh local ledger, migrated database, API and live frontend; API port overridden to 18000 because 8000 belongs to another service |

Core build, unit, chain, migration, and demo checks were executed on November 23, 2026. Local startup, API integration, typecheck, and the final live-browser/production-build checks passed on November 25, 2026. The restricted-shell production build initially failed to parse a TypeScript subprocess's output; the same build passed outside that shell. The live browser test was corrected to explicitly reauthenticate after a full reload, matching the application's in-memory session design.

## Limits and remaining external checks

- The live browser test uses a Phantom-compatible disposable provider. Actual Phantom/Solflare extension approval dialogs and hardware-wallet interaction require manual testing.
- SQLite was used for API tests. Neon/Postgres row-lock concurrency, hosted migrations, Redis multi-worker limits, Docker execution, and Render deployment have not been exercised.
- Current production npm audit has nine moderate affected-package entries cascading from `stream-json` through `jayson` and web3.js. No high/critical production findings remained after dependency overrides. Development-only SPL Token tooling retains a `bigint-buffer` advisory. Audit is not a security review or proof of exploitability/non-exploitability.
- Rust host tests emit upstream macro `target_os=solana` check-cfg warnings. Python tests emit a Starlette/httpx deprecation warning. Node tools emit a transitive punycode deprecation warning. These did not fail the checks.
- The protocol is not independently audited. It has no refund/dispute path, relies on creator/verifier judgments, and currently issues transferable tokens. The README describes these semantics.
- Browser screenshots and disposable session logs are under `.tmp/`, which is excluded from Git. No test signing key is persisted by the browser/API integration tests.
