#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck disable=SC1091
source "$SCRIPT_DIR/common.sh"

CONFIG_FILE="${1:-$SCRIPT_DIR/config.example.yaml}"
MANIFEST_FILE="${2:-$DATA_DIR/manifest.json}"
if [[ ! -f "$CONFIG_FILE" ]]; then
  echo "missing config file: $CONFIG_FILE" >&2
  exit 1
fi
if [[ ! -f "$MANIFEST_FILE" ]]; then
  echo "missing manifest file: $MANIFEST_FILE" >&2
  echo "run $SCRIPT_DIR/run-manifest.sh first" >&2
  exit 1
fi

export HF_TOKEN="${HF_TOKEN:-}"
export RAY_ADDRESS="ray://127.0.0.1:10001"
"$DOWNLOAD_BIN" run \
  --config "$CONFIG_FILE" \
  --manifest "$MANIFEST_FILE"
