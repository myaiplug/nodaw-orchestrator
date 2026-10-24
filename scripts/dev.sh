#!/usr/bin/env bash
# Start the local stack: translator :8710, agents :8720 (dry run), HUD :3000.
# Usage: scripts/dev.sh [--prod]   (--prod runs `next build` + `next start` instead of `next dev`)
# Ctrl+C stops everything.
set -euo pipefail


ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
PY="${PYTHON:-python3}"

if [ ! -x .venv/bin/python ]; then
  echo "[dev] creating .venv"
  "$PY" -m venv .venv
fi
# shellcheck disable=SC1091
source .venv/bin/activate

if ! command -v nodaw-translator-api >/dev/null 2>&1 || ! command -v nodaw-agents >/dev/null 2>&1; then
  echo "[dev] installing Python packages (editable)"
  pip install -q --upgrade pip
  pip install -q -e "packages/translator[api,dev]" -e "packages/engines[dev]" -e "packages/agents[dev]"
fi

if [ ! -d apps/hud/node_modules ]; then
  echo "[dev] installing HUD dependencies"
  if command -v pnpm >/dev/null 2>&1; then (cd apps/hud && pnpm install); else (cd apps/hud && npm install); fi
fi

[ -f fixtures/demo.flp ] || nodaw-translate demo-flp fixtures/demo.flp

for port in 8710 8720 3000; do
  if (exec 3<>"/dev/tcp/127.0.0.1/$port") 2>/dev/null; then
    echo "[dev] port $port is already in use. Stop that process first." >&2
    exit 1
  fi
done

# Stop a process and all of its descendants (servers, sed log prefixers, next workers).
kill_tree() {
  local child
  for child in $(pgrep -P "$1" 2>/dev/null); do kill_tree "$child"; done
  kill "$1" 2>/dev/null || true
}
cleanup() {
  trap - EXIT INT TERM
  echo; echo "[dev] stopping"
  for child in $(pgrep -P $$ 2>/dev/null); do kill_tree "$child"; done
  wait 2>/dev/null || true
}
trap cleanup EXIT INT TERM

export NODAW_HOST="${NODAW_HOST:-127.0.0.1}"
export NODAW_DRY_RUN="${NODAW_DRY_RUN:-1}"

nodaw-translator-api 2>&1 | sed -u 's/^/[translator] /' &
nodaw-agents serve 2>&1 | sed -u 's/^/[agents] /' &

RUNNER=npm; command -v pnpm >/dev/null 2>&1 && RUNNER=pnpm
if [ "${1:-}" = "--prod" ]; then
  (cd apps/hud && $RUNNER run build && $RUNNER run start) 2>&1 | sed -u 's/^/[hud] /' &
else
  (cd apps/hud && $RUNNER run dev) 2>&1 | sed -u 's/^/[hud] /' &
fi

echo "[dev] translator http://127.0.0.1:8710/api/health"
echo "[dev] agents     http://127.0.0.1:8720/api/health  (dry run: $NODAW_DRY_RUN)"
echo "[dev] HUD        http://localhost:3000"
wait
