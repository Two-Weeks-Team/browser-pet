#!/bin/bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
BINDGEN="${MIB_WASM_BINDGEN:-wasm-bindgen}"
RUST_BUILD="${MIB_CARGO:-cargo}"
VERSION=0.2.130
DESTINATION="$ROOT/extension/generated"

if [[ "$("$BINDGEN" --version)" != "wasm-bindgen $VERSION" ]]; then
  echo "Install the matching generator with cargo install --locked wasm-bindgen-cli --version $VERSION" >&2
  exit 1
fi

"$RUST_BUILD" build --locked --release --manifest-path "$ROOT/native/Cargo.toml" \
  --package mib-reading-rules --target wasm32-unknown-unknown --target-dir "$ROOT/native/target"
mkdir -p "$DESTINATION"
"$BINDGEN" "$ROOT/native/target/wasm32-unknown-unknown/release/mib_reading_rules.wasm" \
  --target web --no-typescript --out-name reading_rules --out-dir "$DESTINATION"
