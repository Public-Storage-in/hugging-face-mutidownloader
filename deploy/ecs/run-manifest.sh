#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck disable=SC1091
source "$SCRIPT_DIR/common.sh"

CONFIG_FILE="${1:-$SCRIPT_DIR/config.example.yaml}"
if [[ ! -f "$CONFIG_FILE" ]]; then
  echo "missing config file: $CONFIG_FILE" >&2
  exit 1
fi

mkdir -p "$DATA_DIR"
export HF_TOKEN="${HF_TOKEN:-}"
"$DOWNLOAD_BIN" manifest \
  --config "$CONFIG_FILE" \
  --output "$DATA_DIR/manifest.json"

echo "manifest written to $DATA_DIR/manifest.json"
