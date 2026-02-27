#!/usr/bin/env python3
import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import types
import wave
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from dotenv import load_dotenv


@dataclass
class AudioConfig:
    samplerate: int = 16000
    channels: int = 1
    dtype: str = "float32"


def _prepare_sounddevice_data_pkg() -> bool:
    pyver = f"python{sys.version_info.major}.{sys.version_info.minor}"
    local_venv_lib = Path(__file__).resolve().parent / ".venv" / "lib" / pyver / "site-packages" / "_sounddevice_data" / "portaudio-binaries" / "libportaudio.dylib"
    active_env_lib = Path(sys.prefix) / "lib" / pyver / "site-packages" / "_sounddevice_data" / "portaudio-binaries" / "libportaudio.dylib"
    bundled_lib = Path(__file__).resolve().parent / "portaudio" / "libportaudio.dylib"
    candidates = [
        bundled_lib,
        local_venv_lib,
        active_env_lib,
        Path("/opt/homebrew/lib/libportaudio.dylib"),
        Path("/usr/local/lib/libportaudio.dylib"),
    ]
    lib = next((p for p in candidates if p.exists()), None)
    if not lib:
        return False

    base = Path(tempfile.gettempdir()) / "whisper_dictation_sounddevice" / "_sounddevice_data" / "portaudio-binaries"
    base.mkdir(parents=True, exist_ok=True)
    target = base / "libportaudio.dylib"
    if not target.exists():
        try:
            target.symlink_to(lib)
        except Exception:
            shutil.copy2(lib, target)

    pkg = types.ModuleType("_sounddevice_data")
    pkg.__path__ = [str(base.parent)]
    sys.modules["_sounddevice_data"] = pkg
    return True


def get_sounddevice():
    try:
        import sounddevice as sd  # type: ignore
        return sd
    except OSError as exc:
        msg = str(exc)
        recoverable = ("PortAudio library not found" in msg) or ("libportaudio" in msg) or ("_sounddevice_data" in msg)
        if not recoverable:
            raise
        if not _prepare_sounddevice_data_pkg():
            raise
        sys.modules.pop("sounddevice", None)
        sys.modules.pop("_sounddevice_data", None)
        import sounddevice as sd  # type: ignore
        return sd


def write_wav(path: str, audio: np.ndarray, samplerate: int) -> None:
    pcm = np.clip(audio, -1.0, 1.0)
    pcm = (pcm * 32767.0).astype(np.int16)
    channels = 1 if pcm.ndim == 1 else pcm.shape[1]
    with wave.open(path, "wb") as wf:
        wf.setnchannels(channels)
        wf.setsampwidth(2)
        wf.setframerate(samplerate)
        wf.writeframes(pcm.tobytes())


def copy_to_clipboard(text: str) -> None:
    subprocess.run(["pbcopy"], input=text.encode("utf-8"), check=True)


def auto_paste() -> None:
    script = 'tell application "System Events" to keystroke "v" using command down'
    subprocess.run(["osascript", "-e", script], check=True)


def record_until_enter(config: AudioConfig) -> np.ndarray:
    sd = get_sounddevice()
    frames = []

    def callback(indata, _frames, _time, status):
        if status:
            print(f"[audio] {status}", file=sys.stderr)
        frames.append(indata.copy())

    print("Recording... press Enter to stop.")
    with sd.InputStream(
        samplerate=config.samplerate,
        channels=config.channels,
        dtype=config.dtype,
        callback=callback,
    ):
        input()

    if not frames:
        return np.empty((0, config.channels), dtype=config.dtype)

    return np.concatenate(frames, axis=0)


def transcribe_file_local(wav_path: str, model_path: str, language: str) -> str:
    whisper_cli = shutil.which("whisper-cli")
    if not whisper_cli:
        raise RuntimeError("whisper-cli not found. Install with: brew install whisper-cpp")

    if not os.path.exists(model_path):
        raise RuntimeError(f"Model file not found at: {model_path}")

    with tempfile.TemporaryDirectory() as tmpdir:
        out_base = os.path.join(tmpdir, "transcript")
        cmd = [
            whisper_cli,
            "-m",
            model_path,
            "-f",
            wav_path,
            "-l",
            language,
            "-otxt",
            "-of",
            out_base,
            "-np",
            "-nt",
        ]
        subprocess.run(cmd, check=True)
        txt_path = f"{out_base}.txt"
        if not os.path.exists(txt_path):
            return ""
        with open(txt_path, "r", encoding="utf-8") as f:
            return f.read().strip()


def main() -> int:
    parser = argparse.ArgumentParser(description="macOS dictation using local whisper.cpp speech-to-text")
    parser.add_argument(
        "--local-model-path",
        default=os.path.join(os.path.dirname(__file__), "models", "ggml-small.bin"),
        help="Path to local whisper.cpp GGML model",
    )
    parser.add_argument("--language", default="en", help="Language code for local backend (or 'auto')")
    parser.add_argument("--paste", action="store_true", help="Auto-paste transcribed text into active app")
    parser.add_argument("--no-clipboard", action="store_true", help="Do not copy transcription to clipboard")
    args = parser.parse_args()

    load_dotenv()
    config = AudioConfig()

    print("\nOpenAI Dictation (macOS)")
    print("- Press Enter to start recording")
    print("- Press Enter again to stop and transcribe")
    print("- Type q then Enter to quit\n")

    while True:
        cmd = input("Press Enter to record (q to quit): ").strip().lower()
        if cmd == "q":
            print("Exiting.")
            return 0

        audio = record_until_enter(config)
        if audio.size == 0:
            print("No audio captured. Try again.\n")
            continue

        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
            wav_path = tmp.name

        try:
            write_wav(wav_path, audio, config.samplerate)
            print("Transcribing...")
            text = transcribe_file_local(wav_path, args.local_model_path, args.language)
        finally:
            if os.path.exists(wav_path):
                os.remove(wav_path)

        if not text:
            print("No speech detected.\n")
            continue

        print(f"\nTranscript:\n{text}\n")

        if not args.no_clipboard:
            try:
                copy_to_clipboard(text)
                print("Copied to clipboard.")
            except Exception as e:
                print(f"Clipboard copy failed: {e}", file=sys.stderr)

        if args.paste:
            try:
                auto_paste()
                print("Pasted into active app.")
            except Exception as e:
                print(f"Auto-paste failed: {e}", file=sys.stderr)

        print()


if __name__ == "__main__":
    raise SystemExit(main())
