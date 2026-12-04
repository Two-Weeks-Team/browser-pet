#!/bin/bash
set -euo pipefail
umask 077

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
APP="${MIB_APP_PATH:-$HOME/Applications/Memex in Browser.app}"
DATA="${MIB_HOME:-$HOME/Library/Application Support/MemexInBrowser}"
HOST_DIR="${MIB_NATIVE_HOST_DIR:-}"
BUILD="$ROOT/dist/Memex in Browser.app"
export MIB_HOME="$DATA"

[[ "$APP" == /* && "$APP" == *.app && "$DATA" == /* && "$APP" != "$BUILD" ]] || {
  echo "Use absolute app and data paths outside the build folder." >&2
  exit 2
}
if [[ -n "$HOST_DIR" ]]; then
  if [[ "$HOST_DIR" != /* ]]; then
    echo "Use an absolute native host directory." >&2
    exit 2
  fi
fi
if [[ "$DATA" == / || "$DATA" == "$HOME" ]]; then
  echo "Choose a private Memex data directory." >&2
  exit 2
fi

if [[ -L "$DATA" ]]; then
  echo "The Memex data directory must be a regular private directory." >&2
  exit 2
fi
mkdir -p "$DATA"
MIB_DATA_MODE="$(stat -f '%Lp' "$DATA")"
if (( (8#$MIB_DATA_MODE & 077) != 0 )); then
  echo "The Memex data directory must be private." >&2
  exit 2
fi

"$ROOT/scripts/build_app.sh"
"$ROOT/scripts/install_models.sh"
mkdir -p "$(dirname "$APP")"
MIB_STAGED="$(mktemp -d "$(dirname "$APP")/.memex-install.XXXXXXXX")"
trap 'rm -rf "$MIB_STAGED"' EXIT
/usr/bin/ditto "$BUILD" "$MIB_STAGED/incoming.app"
set -- "$BUILD/Contents/MacOS/mib-relay" install-app --home "$DATA" \
  --app "$APP" --incoming "$MIB_STAGED/incoming.app"
if [[ -n "$HOST_DIR" ]]; then set -- "$@" --manifest-dir "$HOST_DIR"; fi
"$@"

printf '%s\n' "Mac app: $APP" "Chrome extension: $ROOT/extension"
