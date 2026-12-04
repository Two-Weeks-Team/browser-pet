#!/bin/bash
# Fetch only the pinned models. The app uses verified local files at runtime.
set -euo pipefail
umask 077

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
ASSETS="$ROOT/native/model-assets"
MODELS="${MIB_HOME:-$HOME/Library/Application Support/MemexInBrowser}/models"
MODEL_CACHE="${MIB_MODEL_CACHE:-}"
mkdir -p "$MODELS"
STAGE="$(mktemp -d "$MODELS/.model-download.XXXXXXXX")"
trap 'rm -rf "$STAGE"' EXIT

verified() {
  local actual
  [[ -f "$2" ]] || return 1
  actual="$(shasum -a 256 "$2" | awk '{print $1}')"
  [[ "$1" == "$actual" ]]
}

install_model() {
  local target="$MODELS/$1" sums="$2" source="$3" previous="${4:-}"
  local digest filename temp
  mkdir -p "$target"
  while read -r digest filename; do
    if verified "$digest" "$target/$filename"; then continue; fi
    if [[ -e "$target/$filename" || -L "$target/$filename" ]]; then
      echo "Model checksum mismatch: $target/$filename" >&2
      return 1
    fi
    temp="$STAGE/$filename"
    rm -f "$temp"
    if [[ "$filename" == processor_config.json ]]; then
      cp "$ASSETS/processor_config.json" "$temp"
    elif [[ -n "$MODEL_CACHE" ]] && verified "$digest" "$MODEL_CACHE/$1/$filename"; then
      cp "$MODEL_CACHE/$1/$filename" "$temp"
    elif [[ -n "$previous" ]] && verified "$digest" "$previous/$filename"; then
      cp "$previous/$filename" "$temp"
    else
      curl --fail --location --silent --show-error --retry 2 --output "$temp" "$source/$filename"
    fi
    if ! verified "$digest" "$temp"; then
      echo "Downloaded model checksum mismatch: $filename" >&2
      return 1
    fi
    if ! ln "$temp" "$target/$filename" && ! verified "$digest" "$target/$filename"; then
      return 1
    fi
  done < "$ASSETS/$sums"
  echo "Verified local model: $1"
}

case "${1:-all}" in
  all|embedding|wiki) ;;
  *) echo "usage: scripts/install_models.sh [embedding|wiki]" >&2; exit 2 ;;
esac

if [[ "${1:-all}" != wiki ]]; then
  install_model embeddinggemma-2-8bit-image70 embeddinggemma.sha256 \
    https://huggingface.co/mlx-community/embeddinggemma-2-8bit/resolve/7505ef2f8ddef45efef6d060865f27989b3c9cec \
    "$MODELS/embeddinggemma-2-8bit"
fi
if [[ "${1:-all}" != embedding ]]; then
  install_model qwen3-0.6b-4bit qwen3.sha256 \
    https://huggingface.co/mlx-community/Qwen3-0.6B-4bit/resolve/73e3e38d981303bc594367cd910ea6eb48349da8
fi
