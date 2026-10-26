#!/usr/bin/env bash
# Full-stack browser end-to-end run with a STUB LLM server (no API key needed).
#
#   E2E_DATABASE_URL=postgresql+psycopg://user:pw@localhost:5432/expense_e2e bash e2e/run_local.sh
#
# Requires: a throwaway PostgreSQL database (it is migrated and the demo user is re-seeded),
# `pip install -r backend/requirements.txt playwright && playwright install chromium`, and `npm install` in frontend/.
# The stub is not a language model; this verifies wiring, UI flows, fallbacks and isolation, not model quality.
set -euo pipefail
: "${E2E_DATABASE_URL:?set E2E_DATABASE_URL to a throwaway database}"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PY="${PYTHON:-python3}"
pids=()
cleanup() { for p in "${pids[@]}"; do kill "$p" 2>/dev/null || true; done; }
trap cleanup EXIT

"$PY" "$ROOT/e2e/fake_openai_server.py" 9999 >/tmp/e2e_stub.log 2>&1 & pids+=($!)

cd "$ROOT/backend"
export ENV=production SECRET_KEY="e2e-secret-key-0123456789-abcdefghijklmnopqrstuv" CORS_ORIGINS="http://localhost:5173" \
  DATABASE_URL="$E2E_DATABASE_URL" LLM_PROVIDER=openai LLM_API_KEY=stub-key LLM_BASE_URL=http://127.0.0.1:9999/v1 LLM_MODEL=stub-model \
  RATE_LIMIT_ENABLED=true
"$PY" -m alembic upgrade head
"$PY" -m app.seed
"$PY" -m uvicorn app.main:app --port 8000 >/tmp/e2e_api.log 2>&1 & pids+=($!)

cd "$ROOT/frontend"
npx vite --port 5173 --host 127.0.0.1 >/tmp/e2e_web.log 2>&1 & pids+=($!)

for i in $(seq 1 40); do
  curl -sf http://127.0.0.1:8000/health >/dev/null && curl -sf http://127.0.0.1:5173/api/meta >/dev/null && break
  sleep 1; [ "$i" = 40 ] && { echo "stack did not come up; see /tmp/e2e_*.log"; exit 1; }
done
"$PY" "$ROOT/e2e/run_e2e.py" http://127.0.0.1:5173 http://127.0.0.1:9999
