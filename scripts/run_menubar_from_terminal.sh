#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT_DIR"

if [[ ! -x .venv/bin/python ]]; then
  echo "[error] Missing .venv. Run setup first:" >&2
  echo "python3 -m venv .venv && source .venv/bin/activate && pip install -r requirements.txt" >&2
  exit 1
fi

# Stop any old terminal-run instance from this project.
pkill -f "$ROOT_DIR/menubar_dictation.py" >/dev/null 2>&1 || true

export DICTATION_BACKEND=local
export WHISPER_LOCAL_MODEL_PATH="$ROOT_DIR/models/ggml-small.bin"

exec "$ROOT_DIR/.venv/bin/python" "$ROOT_DIR/menubar_dictation.py"
