#!/bin/bash
# Explicit setup download. The running core opens the verified local snapshot.
set -euo pipefail
umask 077

MODEL_PARENT="${MIB_HOME:-$HOME/Library/Application Support/MemexInBrowser}/models"
MODEL="$MODEL_PARENT/embeddinggemma-2-8bit"
REVISION=7505ef2f8ddef45efef6d060865f27989b3c9cec
SOURCE="https://huggingface.co/mlx-community/embeddinggemma-2-8bit/resolve/$REVISION"

mkdir -p "$MODEL_PARENT"
STAGE="$(mktemp -d "$MODEL_PARENT/.embeddinggemma.XXXXXXXX")"
trap 'rm -rf "$STAGE"' EXIT
TARGET="$STAGE"
if [[ -e "$MODEL" ]]; then
  TARGET="$MODEL"
fi

while read -r sha name; do
  if [[ "$TARGET" == "$STAGE" ]]; then
    curl --fail --location --silent --show-error --retry 2 --output "$TARGET/$name" "$SOURCE/$name"
  fi
  actual="$(shasum -a 256 "$TARGET/$name" | awk '{print $1}')"
  if [[ "$actual" != "$sha" ]]; then
    echo "Embedding model checksum mismatch: $name" >&2
    exit 1
  fi
done <<'CHECKSUMS'
35e55812554bf172f9321f5c6a25d58810432db9eeeb38094723a04e8d3dd9af config.json
4d777ef5bdc1aa36227abdfb77c3e49e7b9c892d16e1b6bda41c393504828be4 tokenizer.json
17bd5d6e9364ca49a534e1502076593317c298d4a663623091ed45388f004874 tokenizer_config.json
6b7e97f9687ad422ab3625a1cdf6002892187d7dd04d01b2a09253fa1e5d4cfd model.safetensors
CHECKSUMS

if [[ "$TARGET" == "$STAGE" ]]; then
  # Atomic rename; fail if another installer has already published a directory.
  /usr/bin/python3 -c 'import os, sys; os.rename(sys.argv[1], sys.argv[2])' "$STAGE" "$MODEL"
fi
echo "Verified local EmbeddingGemma 2 model"
