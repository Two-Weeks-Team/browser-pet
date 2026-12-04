#!/bin/bash
# Build "dist/Memex in Browser.app": the Swift menu bar app, a bundled CPython 3.12 and the core.
# Signs locally with an "Apple Development" certificate from the login keychain. No notarisation.
#
#   scripts/build_app.sh
#   SIGN_IDENTITY=<sha1 or name> scripts/build_app.sh   # pick a certificate when several match
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
APP_NAME="Memex in Browser"
APP="$ROOT/dist/$APP_NAME.app"
CACHE="$ROOT/dist/.cache"

# python-build-standalone, pinned. Update all three together.
PBS_TAG="20261201"
PBS_FILE="cpython-3.12.16+${PBS_TAG}-aarch64-apple-darwin-install_only.tar.gz"
PBS_SHA256="0e261d16dc690890b864c7e4895dd353b2b90d53177822ad3c16c5949e1417c2"
PBS_URL="https://github.com/astral-sh/python-build-standalone/releases/download/${PBS_TAG}/${PBS_FILE/+/%2B}"

if [[ "$(uname -m)" != "arm64" ]]; then
  echo "build_app.sh: Apple Silicon only (bundled Python is aarch64)" >&2
  exit 1
fi

# The first valid "Apple Development" identity unless SIGN_IDENTITY is set. codesign -s "Apple Development"
# fails as ambiguous when the keychain holds more than one, so resolve it to a SHA-1 here.
if [[ -z "${SIGN_IDENTITY:-}" ]]; then
  SIGN_IDENTITY="$(security find-identity -v -p codesigning | awk '/"Apple Development/ {print $2; exit}')"
fi
if [[ -z "$SIGN_IDENTITY" ]]; then
  echo "build_app.sh: no \"Apple Development\" signing identity in the keychain" >&2
  exit 1
fi

echo "==> swift build"
swift build -c release --package-path "$ROOT/app"
BIN="$(swift build -c release --package-path "$ROOT/app" --show-bin-path)/MemexInBrowserApp"

echo "==> assemble $APP"
rm -rf "$APP"
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources" "$CACHE"
cp "$BIN" "$APP/Contents/MacOS/MemexInBrowserApp"
cp "$ROOT/app/Info.plist" "$APP/Contents/Info.plist"

echo "==> python $PBS_FILE"
TARBALL="$CACHE/$PBS_FILE"
if [[ ! -f "$TARBALL" ]]; then
  curl --fail --location --silent --show-error -o "$TARBALL.part" "$PBS_URL"
  mv "$TARBALL.part" "$TARBALL"
fi
ACTUAL="$(shasum -a 256 "$TARBALL" | awk '{print $1}')"
if [[ "$ACTUAL" != "$PBS_SHA256" ]]; then
  echo "build_app.sh: SHA-256 mismatch for $PBS_FILE: expected $PBS_SHA256, got $ACTUAL" >&2
  rm -f "$TARBALL"
  exit 1
fi
tar -xzf "$TARBALL" -C "$APP/Contents/Resources"   # creates Resources/python
PY="$APP/Contents/Resources/python/bin/python3"

echo "==> install core"
# -I: isolated mode, so nothing from the builder's user site-packages or PYTHON* variables leaks in.
PIP_DISABLE_PIP_VERSION_CHECK=1 "$PY" -I -m pip install --no-cache-dir --no-warn-script-location --quiet "$ROOT/core[semantic]"
"$PY" -I -c "import memex_in_browser, yaml; print('core', memex_in_browser.__version__, 'PyYAML', yaml.__version__)"
# Compile once now; the app runs Python with -I -B so the signed bundle never changes.
"$PY" -I -m compileall -q "$APP/Contents/Resources/python/lib" >/dev/null || true

echo "==> sign (inner code first, then the bundle)"
sign() { codesign --force --options runtime --timestamp=none -s "$SIGN_IDENTITY" "$@"; }
COUNT=0
while IFS= read -r -d '' f; do
  if file -b "$f" | grep -q "Mach-O"; then
    sign "$f" 2>/dev/null
    COUNT=$((COUNT + 1))
  fi
done < <(find "$APP/Contents/Resources/python" -type f \( -name "*.so" -o -name "*.dylib" -o -perm -u+x \) -print0)
echo "signed $COUNT Mach-O files inside Resources/python"
sign "$APP/Contents/MacOS/MemexInBrowserApp"
sign "$APP"

echo "==> verify"
codesign --verify --strict --deep "$APP"
echo "codesign --verify: ok"
