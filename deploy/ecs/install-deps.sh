#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
ENV_FILE="${ENV_FILE:-$SCRIPT_DIR/.env}"

if [[ ! -f "$ENV_FILE" ]]; then
  echo "copy $SCRIPT_DIR/.env.example to $ENV_FILE and edit it" >&2
  exit 1
fi
# shellcheck disable=SC1090
source "$ENV_FILE"

PROJECT_DIR="${PROJECT_DIR:-/opt/hf-ray-downloader}"
VENV_DIR="${VENV_DIR:-$PROJECT_DIR/.venv}"
PYTHON_BIN="${PYTHON_BIN:-python3.12}"

for command in "$PYTHON_BIN" sudo cp; do
  command -v "$command" >/dev/null 2>&1 || {
    echo "missing command: $command" >&2
    exit 1
  }
done
PYTHON_VERSION="$("$PYTHON_BIN" -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")')"
if [[ "$PYTHON_VERSION" != "3.12" ]]; then
  echo "Python 3.12 is required, found $PYTHON_VERSION" >&2
  exit 1
fi
if ! "$PYTHON_BIN" -c 'import venv' >/dev/null 2>&1; then
  echo "Python 3.12 venv support is missing; install python3.12-venv or the OS equivalent" >&2
  exit 1
fi

sudo mkdir -p "$PROJECT_DIR"
sudo chown -R "$(id -u):$(id -g)" "$PROJECT_DIR"
if [[ "$PROJECT_ROOT" != "$PROJECT_DIR" ]]; then
  mkdir -p "$PROJECT_DIR"
  cp -a "$PROJECT_ROOT/." "$PROJECT_DIR/"
  rm -rf "$PROJECT_DIR/.venv" "$PROJECT_DIR/deploy/ecs/.env"
fi

"$PYTHON_BIN" -m venv "$VENV_DIR"
"$VENV_DIR/bin/python" -m pip install --upgrade pip
"$VENV_DIR/bin/pip" install -e "$PROJECT_DIR"
echo "native dependencies installed in $VENV_DIR"
