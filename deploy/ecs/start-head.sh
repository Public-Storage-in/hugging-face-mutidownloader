#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck disable=SC1091
source "$SCRIPT_DIR/common.sh"

stop_local_ray
nohup "$RAY_BIN" start \
  --head \
  --node-ip-address="$HEAD_PRIVATE_IP" \
  --port=6379 \
  --ray-client-server-port=10001 \
  --dashboard-host=0.0.0.0 \
  --num-cpus=0 \
  --block >"$DATA_DIR/ray-head.log" 2>&1 &
echo $! > "$DATA_DIR/ray-head.pid"

HEAD_PID="$(cat "$DATA_DIR/ray-head.pid")"
wait_for_pid "$HEAD_PID" "Ray Head" "$DATA_DIR/ray-head.log"
wait_for_ray_status "$HEAD_PRIVATE_IP:6379" "$DATA_DIR/ray-head.log"
echo "Ray Head started successfully: $HEAD_PRIVATE_IP:6379 (PID $HEAD_PID)"
