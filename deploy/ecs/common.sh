#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
ENV_FILE="${ENV_FILE:-$SCRIPT_DIR/.env}"

if [[ ! -f "$ENV_FILE" ]]; then
  echo "missing env file: $ENV_FILE" >&2
  echo "copy $SCRIPT_DIR/.env.example to $ENV_FILE and edit it" >&2
  exit 1
fi

# shellcheck disable=SC1090
source "$ENV_FILE"

: "${HEAD_PRIVATE_IP:?HEAD_PRIVATE_IP is required}"
: "${PROJECT_DIR:?PROJECT_DIR is required}"
: "${DATA_DIR:?DATA_DIR is required}"
: "${HF_CACHE_DIR:?HF_CACHE_DIR is required}"
: "${HF_TEMP_DIR:?HF_TEMP_DIR is required}"
: "${FSX_MOUNT_POINT:?FSX_MOUNT_POINT is required}"
: "${FSX_BUCKET:?FSX_BUCKET is required}"
: "${FSX_REGION:?FSX_REGION is required}"
: "${FSX_ENDPOINT:?FSX_ENDPOINT is required}"

mkdir -p "$DATA_DIR/state" "$HF_CACHE_DIR" "$HF_TEMP_DIR"

VENV_DIR="${VENV_DIR:-$PROJECT_DIR/.venv}"
PYTHON_BIN="$VENV_DIR/bin/python"
RAY_BIN="$VENV_DIR/bin/ray"
DOWNLOAD_BIN="$VENV_DIR/bin/hf-ray-download"

if [[ ! -x "$RAY_BIN" || ! -x "$DOWNLOAD_BIN" ]]; then
  echo "Python environment is not installed: $VENV_DIR" >&2
  echo "run install-deps.sh on this ECS first" >&2
  exit 1
fi

if ! mountpoint -q "$FSX_MOUNT_POINT"; then
  echo "FSX is not mounted at $FSX_MOUNT_POINT" >&2
  echo "run mount-fsx.sh on this ECS first" >&2
  exit 1
fi

stop_local_ray() {
  local pid_file
  for pid_file in "$DATA_DIR/ray-worker.pid" "$DATA_DIR/ray-head.pid"; do
    if [[ -f "$pid_file" ]]; then
      local pid
      pid="$(cat "$pid_file")"
      if kill -0 "$pid" >/dev/null 2>&1; then
        kill "$pid" >/dev/null 2>&1 || true
        for _ in {1..10}; do
          kill -0 "$pid" >/dev/null 2>&1 || break
          sleep 1
        done
      fi
      rm -f "$pid_file"
    fi
  done
  "$RAY_BIN" stop >/dev/null 2>&1 || true
}

wait_for_pid() {
  local pid="$1"
  local label="$2"
  local log_file="$3"
  for _ in {1..30}; do
    if ! kill -0 "$pid" >/dev/null 2>&1; then
      echo "$label failed to stay running; see $log_file" >&2
      tail -n 40 "$log_file" >&2 || true
      return 1
    fi
    sleep 1
  done
}

wait_for_ray_status() {
  local address="$1"
  local log_file="$2"
  for _ in {1..30}; do
    if "$RAY_BIN" status --address="$address" >"$DATA_DIR/ray-status.tmp" 2>"$DATA_DIR/ray-status.error"; then
      rm -f "$DATA_DIR/ray-status.tmp" "$DATA_DIR/ray-status.error"
      return 0
    fi
    sleep 1
  done
  echo "Ray cluster is not ready at $address; see $log_file" >&2
  cat "$DATA_DIR/ray-status.error" >&2 || true
  tail -n 40 "$log_file" >&2 || true
  return 1
}

wait_for_ray_node() {
  local address="$1"
  local node_ip="$2"
  local log_file="$3"
  for _ in {1..30}; do
    if "$RAY_BIN" list nodes --format=json --address="$address" \
      2>"$DATA_DIR/ray-status.error" | grep -Fq "$node_ip"; then
      rm -f "$DATA_DIR/ray-status.error"
      return 0
    fi
    sleep 1
  done
  echo "Ray node $node_ip did not join cluster $address; see $log_file" >&2
  cat "$DATA_DIR/ray-status.error" >&2 || true
  tail -n 40 "$log_file" >&2 || true
  return 1
}
