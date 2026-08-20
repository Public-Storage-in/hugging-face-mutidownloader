#!/usr/bin/env bash
set -euo pipefail

ARCH="$(uname -m)"
command -v curl >/dev/null 2>&1 || {
  echo "missing command: curl" >&2
  exit 1
}
case "$ARCH" in
  x86_64) FSX_ARCH=amd64; RPM_PACKAGE=fsx_x86_64.rpm ;;
  aarch64|arm64) FSX_ARCH=arm64; RPM_PACKAGE=fsx_aarch64.rpm ;;
  *) echo "unsupported architecture: $ARCH" >&2; exit 1 ;;
esac

BASE_URL="https://m645b3e1bb36e-mrap.mrap.accesspoint.tos-global.volces.com/linux/$FSX_ARCH/fsx/latest"
TMP_DIR="$(mktemp -d)"
trap 'rm -rf "$TMP_DIR"' EXIT

if command -v dpkg >/dev/null 2>&1; then
  PACKAGE="$TMP_DIR/fsx_${FSX_ARCH}.deb"
  curl -fL "$BASE_URL/fsx_${FSX_ARCH}.deb" -o "$PACKAGE"
  sudo dpkg -i "$PACKAGE"
elif command -v rpm >/dev/null 2>&1; then
  PACKAGE="$TMP_DIR/$RPM_PACKAGE"
  curl -fL "$BASE_URL/$RPM_PACKAGE" -o "$PACKAGE"
  sudo rpm -Uvh "$PACKAGE"
else
  echo "install-fsx.sh supports DEB or RPM based Linux only" >&2
  exit 1
fi

fsx -v
