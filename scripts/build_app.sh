#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT_DIR"

if [[ ! -d .venv ]]; then
  echo "[error] .venv not found. Create it first:" >&2
  echo "python3 -m venv .venv && source .venv/bin/activate" >&2
  exit 1
fi

source .venv/bin/activate
pip install -r requirements.txt

rm -rf build dist
python setup.py py2app

echo
echo "Built app: $ROOT_DIR/dist/Whisper Dictation.app"
echo "Launching..."
open "$ROOT_DIR/dist/Whisper Dictation.app"
