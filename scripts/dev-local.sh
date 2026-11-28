#!/usr/bin/env bash
# A disposable local chain + SQLite API + live wallet UI. No remote deployment.
set -euo pipefail
ROOT=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
cd "$ROOT"
export PATH="${SOLANA_BIN_DIR:-$HOME/.local/share/solana/install/active_release/bin}:$PATH"
PYTHON="$ROOT/backend/.venv/bin/python"
export API_PORT="${API_PORT:-8000}" WEB_PORT="${WEB_PORT:-3000}"
for binary in solana-test-validator node npm; do
  command -v "$binary" >/dev/null || { echo "Missing command: $binary" >&2; exit 1; }
done
[[ -x "$PYTHON" ]] || { echo 'Install backend/.venv using README.md first.' >&2; exit 1; }
[[ -d frontend/node_modules ]] || { echo 'Run npm ci in frontend first.' >&2; exit 1; }
[[ -f target/deploy/collabforge.so ]] || { echo 'Run anchor build first.' >&2; exit 1; }
"$PYTHON" - <<'PY'
import os, socket
for port in (int(os.environ['WEB_PORT']), int(os.environ['API_PORT']), 18899, 18900, 19900):
    with socket.socket() as sock:
        try:
            sock.bind(('127.0.0.1', port))
        except OSError:
            raise SystemExit(f'Port {port} is busy. Stop the previous local session first.')
PY
mkdir -p .tmp
SESSION=$(mktemp -d "$ROOT/.tmp/local-session.XXXXXX")
export TMPDIR="$SESSION"
PROGRAM_ID=$("$PYTHON" -c 'import json; print(json.load(open("idl/collabforge.json"))["address"])')
export PROGRAM_ID SOLANA_NETWORK=localnet SOLANA_RPC_URL=http://127.0.0.1:18899
export ENVIRONMENT=development AUTH_DOMAIN="http://localhost:$WEB_PORT" CORS_ORIGINS="http://localhost:$WEB_PORT"
export DATABASE_URL="sqlite:///$SESSION/collabforge.db"
JWT_SECRET=$("$PYTHON" -c 'import secrets; print(secrets.token_urlsafe(48))')
export JWT_SECRET REDIS_URL= JWT_MINUTES=30
export NEXT_PUBLIC_PROGRAM_ID="$PROGRAM_ID" NEXT_PUBLIC_SOLANA_NETWORK=localnet
export NEXT_PUBLIC_RPC_URL="$SOLANA_RPC_URL" NEXT_PUBLIC_API_URL="http://localhost:$API_PORT"
export NEXT_PUBLIC_DEMO_MODE=false NEXT_TELEMETRY_DISABLED=1
PIDS=()
cleanup() {
  trap - EXIT INT TERM
  for pid in "${PIDS[@]}"; do kill "$pid" 2>/dev/null || true; done
  for pid in "${PIDS[@]}"; do wait "$pid" 2>/dev/null || true; done
  echo "Local session stopped. Logs and disposable state: $SESSION"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
solana-test-validator --ledger "$SESSION/ledger" \
  --rpc-port 18899 --faucet-port 19900 --gossip-port 18898 \
  --dynamic-port-range 20000-20040 --bind-address 127.0.0.1 \
  --bpf-program "$PROGRAM_ID" "$ROOT/target/deploy/collabforge.so" --quiet \
  >"$SESSION/validator.log" 2>&1 &
PIDS+=("$!")
"$PYTHON" - <<'PY'
import json, time, urllib.request
for _ in range(90):
    try:
        request = urllib.request.Request('http://127.0.0.1:18899', data=json.dumps({'jsonrpc':'2.0','id':1,'method':'getHealth'}).encode(), headers={'Content-Type':'application/json'})
        if json.load(urllib.request.urlopen(request, timeout=1)).get('result') == 'ok':
            break
    except Exception:
        pass
    time.sleep(1)
else:
    raise SystemExit('Validator failed to start; inspect the session validator.log.')
PY
(cd backend && "$ROOT/backend/.venv/bin/alembic" upgrade head)
(cd backend && exec "$PYTHON" -m uvicorn app.main:app --host 127.0.0.1 --port "$API_PORT") \
  >"$SESSION/api.log" 2>&1 &
PIDS+=("$!")
(cd frontend && exec node node_modules/next/dist/bin/next dev --hostname 127.0.0.1 --port "$WEB_PORT") \
  >"$SESSION/frontend.log" 2>&1 &
PIDS+=("$!")
printf '\nCollabForge local session\nUI: http://localhost:%s\nAPI: http://localhost:%s/docs\nRPC: http://127.0.0.1:18899\nLogs: %s\n\n' "$WEB_PORT" "$API_PORT" "$SESSION"
echo 'Configure your wallet for this local RPC. Fund its PUBLIC address with:'
echo 'solana airdrop 2 YOUR_WALLET_PUBLIC_ADDRESS --url http://127.0.0.1:18899'
echo 'Each run starts an empty chain and database. Ctrl+C stops this session.'
while true; do
  for pid in "${PIDS[@]}"; do
    kill -0 "$pid" 2>/dev/null || { echo 'A service exited. Inspect the session logs.' >&2; exit 1; }
  done
  sleep 2
done
