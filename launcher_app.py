#!/usr/bin/env python3
import subprocess
import sys
from pathlib import Path


def applescript_escape(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"')


def find_project_root() -> Path:
    here = Path(__file__).resolve()
    for parent in here.parents:
        if (parent / "menubar_dictation.py").exists() and (parent / ".venv" / "bin" / "python").exists():
            return parent
    # Fallback for typical py2app dist layout:
    # <project>/dist/Whisper Dictation.app/Contents/Resources/launcher_app.py
    if len(here.parents) >= 5:
        return here.parents[4]
    return Path.cwd()


def main() -> int:
    project_root = find_project_root()
    runner = project_root / "scripts" / "run_menubar_from_terminal.sh"

    if not runner.exists():
        msg = f'display dialog "Runner script not found: {runner}" with title "Whisper Dictation" buttons {{"OK"}} default button "OK"'
        subprocess.run(["osascript", "-e", msg], check=False)
        return 1

    cmd = f'cd "{project_root}" && "{runner}"'
    script = (
        'tell application "Terminal"\n'
        "  activate\n"
        f'  do script "{applescript_escape(cmd)}"\n'
        "end tell"
    )
    subprocess.run(["osascript", "-e", script], check=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

