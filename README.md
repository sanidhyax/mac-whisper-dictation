# Whisper Dictation (Local-Only, macOS)

Local speech-to-text dictation for macOS using `whisper.cpp` (`small` model), with:
- CLI dictation
- Menubar app + hotkey
- Optional auto-paste to your last active app

This project is configured for **local-only transcription**. Audio/text is not sent to OpenAI.

## Privacy Behavior
- Uses local `whisper.cpp` model (`ggml-small.bin`)
- No transcript history is stored in app memory/files
- For auto-paste, clipboard is used briefly and then cleared

## Requirements
- macOS
- Python 3.10+
- Homebrew

## Quick Start

```bash
cd mac-whisper-dictation
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
./scripts/setup_local_small.sh
```

## Run (CLI)

```bash
python dictate.py --local-model-path ./models/ggml-small.bin --language en
```

## Run (Menubar, Terminal Mode)

Recommended (most reliable):

```bash
./scripts/run_menubar_from_terminal.sh
```

Hotkey:
- `Cmd + Shift + D` to start/stop dictation

## Build Launcher App

The `.app` is a launcher that starts the known-good terminal runner.

```bash
./scripts/build_app.sh
open "dist/Whisper Dictation.app"
```

## macOS Permissions
Grant permissions to the app/process you use:
- `Microphone`
- `Accessibility`
- `Input Monitoring`

If running from terminal, grant these to `Terminal`.
If running via `.app`, grant to `Whisper Dictation`.

## Scripts
- `scripts/setup_local_small.sh`: installs `whisper.cpp` and downloads `ggml-small.bin`
- `scripts/run_menubar_from_terminal.sh`: starts menubar dictation from project `.venv`
- `scripts/build_app.sh`: builds launcher app via `py2app`

## Notes
- Large model binaries are not tracked in git.
- If needed, delete local model and re-download:

```bash
rm -f models/ggml-small.bin
./scripts/setup_local_small.sh
```
