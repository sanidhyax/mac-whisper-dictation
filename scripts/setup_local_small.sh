#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
MODEL_DIR="$ROOT_DIR/models"
MODEL_PATH="$MODEL_DIR/ggml-small.bin"

mkdir -p "$MODEL_DIR"

if ! command -v whisper-cli >/dev/null 2>&1; then
  echo "Installing whisper.cpp..."
  brew install whisper-cpp
fi

if [[ ! -f "$MODEL_PATH" ]]; then
  echo "Downloading small model to $MODEL_PATH"
  curl -L -o "$MODEL_PATH" https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-small.bin
else
  echo "Model already exists: $MODEL_PATH"
fi

echo "Done. Local small model is ready."
