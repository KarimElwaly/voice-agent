#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

PY="$ROOT_DIR/.venv/bin/python"
if [[ ! -x "$PY" ]]; then
  echo "Missing virtual environment at $PY. Create it with: uv venv .venv --python 3.11" >&2
  exit 1
fi

if [[ ! -f "$ROOT_DIR/.env" ]]; then
  cp "$ROOT_DIR/.env.example" "$ROOT_DIR/.env"
  echo "[setup] Copied .env.example -> .env"
fi

set -a
# shellcheck disable=SC1091
source "$ROOT_DIR/.env"
set +a
export OPENBLAS_NUM_THREADS="${OPENBLAS_NUM_THREADS:-1}"
export OMP_NUM_THREADS="${OMP_NUM_THREADS:-1}"
export MKL_NUM_THREADS="${MKL_NUM_THREADS:-1}"

WITH_SIP="${1:-}"
echo "[1/5] Starting Redis + LiveKit Server..."
if [[ "$WITH_SIP" == "--with-sip" ]]; then
  docker compose --profile sip up -d
else
  docker compose up -d
fi

VOICEGW_PORT="${VOICEGW_PORT:-8000}"
VOICEGW_HEALTH_URL="${VOICEGW_HEALTH_URL:-http://127.0.0.1:${VOICEGW_PORT}/healthz}"
BACKEND_PORT="${BACKEND_PORT:-8080}"
LLM_BASE="${LLM_BASE_URL:-http://127.0.0.1:1234/v1}"

echo "[2/5] Checking LLM endpoint (${LLM_BASE%/}/models)..."
if curl -fsS "${LLM_BASE%/}/models" >/dev/null 2>&1; then
  echo "      LLM endpoint reachable."
else
  echo "WARNING: LLM endpoint at ${LLM_BASE} is not reachable yet."
fi

cleanup() {
  echo "Stopping local services..."
  for pid in "${AGENT_PID:-}" "${BACKEND_PID:-}" "${VOICEGW_PID:-}"; do
    if [[ -n "$pid" ]] && kill -0 "$pid" 2>/dev/null; then
      kill "$pid" 2>/dev/null || true
    fi
  done
}
trap cleanup EXIT INT TERM

echo "[3/5] Starting voicegw on 127.0.0.1:${VOICEGW_PORT}..."
"$PY" -m voicegw.cli serve --host 127.0.0.1 --port "$VOICEGW_PORT" &
VOICEGW_PID=$!

for _ in $(seq 1 90); do
  sleep 2
  if curl -fsS "$VOICEGW_HEALTH_URL" | grep -q '"status":"ok"'; then
    echo "      voicegw healthy."
    break
  fi
done

echo "[4/5] Starting FastAPI Backend & Web Test UI on http://127.0.0.1:${BACKEND_PORT}..."
if [[ ! -f "$ROOT_DIR/web/dist/index.html" ]] && command -v pnpm >/dev/null 2>&1; then
  if [[ ! -d "$ROOT_DIR/web/node_modules" ]]; then
    pnpm --dir "$ROOT_DIR/web" install
  fi
  pnpm --dir "$ROOT_DIR/web" build
fi
"$PY" -m uvicorn backend.app:app --host 127.0.0.1 --port "$BACKEND_PORT" &
BACKEND_PID=$!
sleep 2

echo "[5/5] Starting LiveKit Agent Worker..."
"$PY" -m agent.main start &
AGENT_PID=$!

echo "All services running! Open http://127.0.0.1:${BACKEND_PORT}"
wait

