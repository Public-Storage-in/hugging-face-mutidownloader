#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ENV_FILE="${ENV_FILE:-$SCRIPT_DIR/.env}"
if [[ -f "$ENV_FILE" ]]; then
  # shellcheck disable=SC1090
  source "$ENV_FILE"
fi
DATA_DIR="${DATA_DIR:-/data/hf-ray-downloader}"
VENV_DIR="${VENV_DIR:-${PROJECT_DIR:-/opt/hf-ray-downloader}/.venv}"

for pid_file in "$DATA_DIR/ray-worker.pid" "$DATA_DIR/ray-head.pid"; do
  if [[ -f "$pid_file" ]]; then
    kill "$(cat "$pid_file")" 2>/dev/null || true
    rm -f "$pid_file"
  fi
done
"$VENV_DIR/bin/ray" stop >/dev/null 2>&1 || true
echo "Ray processes stopped"
