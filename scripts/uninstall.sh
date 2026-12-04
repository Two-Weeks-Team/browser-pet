#!/bin/bash
set -euo pipefail

APP="${MIB_APP_PATH:-$HOME/Applications/Memex in Browser.app}"
DATA="${MIB_HOME:-$HOME/Library/Application Support/MemexInBrowser}"
if [[ "$#" != 1 || "$1" != --purge ]]; then
  echo "Usage: scripts/uninstall.sh --purge" >&2
  exit 2
fi
if [[ "$APP" != /* || "$DATA" != /* ]]; then
  echo "Use absolute app and data paths." >&2
  exit 2
fi
if [[ ! -e "$APP" && ! -e "$DATA" ]]; then
  exit 0
fi
"$APP/Contents/MacOS/mib-relay" uninstall-app --app "$APP" --home "$DATA"
