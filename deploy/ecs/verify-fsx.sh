#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
source "$SCRIPT_DIR/.env"

mountpoint -q "$FSX_MOUNT_POINT"
TEST_FILE="$FSX_MOUNT_POINT/.hf-ray-downloader-write-test-$$"
printf 'fsx write test\n' > "$TEST_FILE"
test "$(cat "$TEST_FILE")" = "fsx write test"
rm -f "$TEST_FILE"
echo "FSX read/write check passed: $FSX_MOUNT_POINT"
