#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ENV_FILE="${ENV_FILE:-$SCRIPT_DIR/.env}"
source "$ENV_FILE"

: "${FSX_MOUNT_POINT:?FSX_MOUNT_POINT is required}"
: "${FSX_BUCKET:?FSX_BUCKET is required}"
: "${FSX_REGION:?FSX_REGION is required}"
: "${FSX_ENDPOINT:?FSX_ENDPOINT is required}"

sudo mkdir -p "$FSX_MOUNT_POINT"
if mountpoint -q "$FSX_MOUNT_POINT"; then
  echo "already mounted: $FSX_MOUNT_POINT"
  exit 0
fi

OPTIONS=(
  "region=$FSX_REGION"
  "endpoint=$FSX_ENDPOINT"
  "compatible_mode=true"
  "tos_allow_delete"
  "no_writeback_cache"
  "file_mode=0777"
  "dir_mode=0777"
)
if [[ -n "${FSX_AUTH_ROLE_TRN:-}" ]]; then
  OPTIONS+=("tos_auth_role_trn=$FSX_AUTH_ROLE_TRN" "tos_auth_type=IMDS")
elif [[ -n "${FSX_CREDENTIAL_FILE:-}" ]]; then
  OPTIONS+=("credential_filepath=$FSX_CREDENTIAL_FILE")
else
  echo "set FSX_AUTH_ROLE_TRN or FSX_CREDENTIAL_FILE in $ENV_FILE" >&2
  exit 1
fi

SOURCE="/tos/$FSX_BUCKET"
if [[ -n "${FSX_PREFIX:-}" ]]; then
  SOURCE="$SOURCE:/$FSX_PREFIX"
fi
sudo mount -t fsx "$SOURCE" "$FSX_MOUNT_POINT" -o "$(IFS=,; echo "${OPTIONS[*]}")"
df -h "$FSX_MOUNT_POINT"
