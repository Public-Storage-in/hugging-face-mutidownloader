#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck disable=SC1091
source "$SCRIPT_DIR/common.sh"

: "${WORKER_PRIVATE_IP:?WORKER_PRIVATE_IP is required}"
WORKER_CPUS="${WORKER_CPUS:-16}"

stop_local_ray
export HF_HOME="$HF_CACHE_DIR"
nohup "$RAY_BIN" start \
  --address="$HEAD_PRIVATE_IP:6379" \
  --node-ip-address="$WORKER_PRIVATE_IP" \
  --num-cpus="$WORKER_CPUS" \
  --block >"$DATA_DIR/ray-worker.log" 2>&1 &
echo $! > "$DATA_DIR/ray-worker.pid"

WORKER_PID="$(cat "$DATA_DIR/ray-worker.pid")"
wait_for_pid "$WORKER_PID" "Ray Worker" "$DATA_DIR/ray-worker.log"
wait_for_ray_status "$HEAD_PRIVATE_IP:6379" "$DATA_DIR/ray-worker.log"
wait_for_ray_node "$HEAD_PRIVATE_IP:6379" "$WORKER_PRIVATE_IP" "$DATA_DIR/ray-worker.log"
echo "Ray Worker started successfully: $WORKER_PRIVATE_IP, CPUs=$WORKER_CPUS (PID $WORKER_PID)"
