#!/usr/bin/env python3
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import types
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import numpy as np
import rumps
from dotenv import load_dotenv
from pynput import keyboard

HOTKEY_KEYS = {keyboard.Key.cmd, keyboard.Key.shift, keyboard.KeyCode.from_char("d")}
TERMINAL_APP_NAMES = {"Terminal", "iTerm2", "Warp", "Hyper", "Alacritty", "kitty"}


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
    # Avoid external libsndfile dependency to keep .app launch stable.
    pcm = np.clip(audio, -1.0, 1.0)
    pcm = (pcm * 32767.0).astype(np.int16)
    channels = 1 if pcm.ndim == 1 else pcm.shape[1]
    with wave.open(path, "wb") as wf:
        wf.setnchannels(channels)
        wf.setsampwidth(2)
        wf.setframerate(samplerate)
        wf.writeframes(pcm.tobytes())


class DictationEngine:
    def __init__(
        self,
        backend: str,
        client: Optional[object] = None,
        model: str = "whisper-1",
        local_model_path: str = "",
        language: str = "en",
    ) -> None:
        self.backend = backend
        self.client = client
        self.model = model
        self.local_model_path = local_model_path
        self.language = language
        self.config = AudioConfig()
        self._frames = []
        self._lock = threading.Lock()
        self._stream = None
        self.is_recording = False

    def _callback(self, indata, _frames, _time, _status) -> None:
        with self._lock:
            self._frames.append(indata.copy())

    def start(self) -> None:
        if self.is_recording:
            return
        sd = get_sounddevice()
        with self._lock:
            self._frames = []
        self._stream = sd.InputStream(
            samplerate=self.config.samplerate,
            channels=self.config.channels,
            dtype=self.config.dtype,
            callback=self._callback,
        )
        self._stream.start()
        self.is_recording = True

    def stop_and_transcribe(self) -> str:
        if not self.is_recording:
            return ""

        assert self._stream is not None
        self._stream.stop()
        self._stream.close()
        self._stream = None
        self.is_recording = False

        with self._lock:
            frames = self._frames
            self._frames = []

        if not frames:
            return ""

        audio = np.concatenate(frames, axis=0)
        if audio.size == 0:
            return ""

        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
            wav_path = tmp.name

        try:
            write_wav(wav_path, audio, self.config.samplerate)
            if self.backend == "local":
                whisper_cli = shutil.which("whisper-cli")
                if not whisper_cli:
                    raise RuntimeError("whisper-cli not found. Install with: brew install whisper-cpp")
                if not os.path.exists(self.local_model_path):
                    raise RuntimeError(f"Local model missing: {self.local_model_path}")

                with tempfile.TemporaryDirectory() as tmpdir:
                    out_base = os.path.join(tmpdir, "transcript")
                    cmd = [
                        whisper_cli,
                        "-m",
                        self.local_model_path,
                        "-f",
                        wav_path,
                        "-l",
                        self.language,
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

            raise RuntimeError("OpenAI backend is disabled in privacy mode")
        finally:
            if os.path.exists(wav_path):
                os.remove(wav_path)


def copy_to_clipboard(text: str) -> None:
    subprocess.run(["pbcopy"], input=text.encode("utf-8"), check=True)


def auto_paste() -> None:
    script = 'tell application "System Events" to keystroke "v" using command down'
    subprocess.run(["osascript", "-e", script], check=True)


def paste_text_at_cursor(text: str) -> None:
    # Uses clipboard only as a temporary transport and clears it immediately.
    copy_to_clipboard(text)
    auto_paste()
    subprocess.run(["pbcopy"], input=b"", check=False)


def get_frontmost_app_name() -> str:
    script = 'tell application "System Events" to get name of first application process whose frontmost is true'
    result = subprocess.run(["osascript", "-e", script], capture_output=True, text=True, check=True)
    return result.stdout.strip()


def activate_app(app_name: str) -> None:
    if not app_name:
        return
    script = f'tell application "{app_name}" to activate'
    subprocess.run(["osascript", "-e", script], check=True)


def is_terminal_app(app_name: str) -> bool:
    return app_name.strip() in TERMINAL_APP_NAMES


def show_dialog(title: str, message: str) -> None:
    print(f"{title}: {message}", file=sys.stderr)
    script = f'display dialog "{message.replace("\"", "\\\"")}" with title "{title.replace("\"", "\\\"")}" buttons {{"OK"}} default button "OK"'
    try:
        subprocess.run(["osascript", "-e", script], check=False)
    except Exception:
        pass


def load_api_key() -> str | None:
    # Finder-launched .app doesn't inherit shell env; load from common locations.
    env_paths = [
        Path.cwd() / ".env",
        Path(__file__).resolve().parent / ".env",
        Path.home() / ".whisper-dictation.env",
    ]
    for env_path in env_paths:
        if env_path.exists():
            load_dotenv(dotenv_path=env_path, override=False)

    api_key = os.getenv("OPENAI_API_KEY", "").strip()
    if not api_key or api_key == "REPLACE_WITH_NEW_KEY":
        return None
    return api_key


class DictationMenuBarApp(rumps.App):
    def __init__(
        self,
        backend: str,
        client: Optional[object] = None,
        model: str = "whisper-1",
        local_model_path: str = "",
        language: str = "en",
    ) -> None:
        super().__init__("Dict", quit_button=None)
        self.engine = DictationEngine(
            backend=backend,
            client=client,
            model=model,
            local_model_path=local_model_path,
            language=language,
        )
        self.last_transcript = ""
        self.auto_paste_enabled = False
        self._pressed = set()
        self._hotkey_armed = True
        self._busy = False
        self._hotkey_status = "Hotkey: Cmd+Shift+D"
        self.listener = None
        self._paste_target_app = ""
        self._recording_target_app = ""

        self.menu = [
            rumps.MenuItem("Start Dictation", callback=self.start_dictation),
            rumps.MenuItem("Stop + Transcribe", callback=self.stop_dictation),
            None,
            rumps.MenuItem(self._hotkey_status),
            rumps.MenuItem("Auto-paste: Off", callback=self.toggle_autopaste),
            rumps.MenuItem("Set Paste Target: Frontmost App", callback=self.set_paste_target_frontmost),
            rumps.MenuItem("Paste Last Transcript", callback=self.paste_last_transcript),
            rumps.MenuItem("Show Last Transcript", callback=self.show_last_transcript),
            None,
            rumps.MenuItem("Quit", callback=self.quit_app),
        ]

        try:
            self.listener = keyboard.Listener(on_press=self._on_press, on_release=self._on_release)
            self.listener.daemon = True
            self.listener.start()
        except Exception:
            self._hotkey_status = "Hotkey unavailable (use menu)"
            self.menu["Hotkey: Cmd+Shift+D"].title = self._hotkey_status

    def _set_idle(self) -> None:
        self.title = "Dict"

    def _set_recording(self) -> None:
        self.title = "REC"

    def _set_busy(self) -> None:
        self.title = "..."

    def _start_dictation_internal(self) -> None:
        if self._busy or self.engine.is_recording:
            return
        try:
            frontmost = get_frontmost_app_name()
            # Capture target app at record start and reuse it at paste time.
            if frontmost and not is_terminal_app(frontmost):
                self._paste_target_app = frontmost
                self._recording_target_app = frontmost
            else:
                self._recording_target_app = self._paste_target_app
            self.engine.start()
            self._set_recording()
            detail = "Press Cmd+Shift+D to stop" if self._hotkey_status.startswith("Hotkey: Cmd") else "Use menu: Stop + Transcribe"
            rumps.notification("Dictation", "Recording started", detail)
        except Exception as exc:
            self._set_idle()
            rumps.alert(title="Audio Error", message=str(exc))

    def _stop_dictation_internal(self) -> None:
        if self._busy or not self.engine.is_recording:
            return

        def worker() -> None:
            self._busy = True
            self._set_busy()
            try:
                text = self.engine.stop_and_transcribe()
                if text:
                    if self.auto_paste_enabled:
                        target = self._recording_target_app or self._paste_target_app
                        if target and not is_terminal_app(target):
                            activate_app(target)
                            time.sleep(0.08)
                        paste_text_at_cursor(text)
                        rumps.notification("Dictation", "Transcription complete", "Pasted to last active app")
                    else:
                        rumps.notification("Dictation", "Transcription complete", "Auto-paste is off (no transcript retained)")
                else:
                    rumps.notification("Dictation", "No speech detected", "Try again")
            except Exception as exc:
                rumps.notification("Dictation Error", "Failed to transcribe", str(exc)[:180])
            finally:
                self._busy = False
                self._set_idle()

        threading.Thread(target=worker, daemon=True).start()

    def _toggle_dictation_internal(self) -> None:
        if self.engine.is_recording:
            self._stop_dictation_internal()
        else:
            self._start_dictation_internal()

    def _matches_hotkey(self) -> bool:
        return all(k in self._pressed for k in HOTKEY_KEYS)

    def _on_press(self, key) -> None:
        self._pressed.add(key)
        if self._hotkey_armed and self._matches_hotkey():
            self._hotkey_armed = False
            self._toggle_dictation_internal()

    def _on_release(self, key) -> None:
        if key in self._pressed:
            self._pressed.remove(key)
        if not self._matches_hotkey():
            self._hotkey_armed = True

    def start_dictation(self, _sender) -> None:
        self._start_dictation_internal()

    def stop_dictation(self, _sender) -> None:
        self._stop_dictation_internal()

    def toggle_autopaste(self, sender) -> None:
        self.auto_paste_enabled = not self.auto_paste_enabled
        sender.title = f"Auto-paste: {'On' if self.auto_paste_enabled else 'Off'}"

    def paste_last_transcript(self, _sender) -> None:
        rumps.alert(title="Privacy Mode", message="Transcript history is disabled")

    def show_last_transcript(self, _sender) -> None:
        rumps.alert(title="Privacy Mode", message="Transcript history is disabled")

    def set_paste_target_frontmost(self, _sender) -> None:
        try:
            app_name = get_frontmost_app_name()
            if not app_name:
                rumps.alert(title="Paste Target", message="Could not detect frontmost app")
                return
            self._paste_target_app = app_name
            rumps.notification("Paste Target Set", app_name, "Transcripts will paste here")
        except Exception as exc:
            rumps.alert(title="Paste Target Error", message=str(exc))

    def quit_app(self, _sender) -> None:
        try:
            self.listener.stop()
        except Exception:
            pass
        rumps.quit_application()


def main() -> None:
    load_dotenv()
    backend = "local"
    model = os.getenv("OPENAI_STT_MODEL", "whisper-1")
    local_model_path = os.getenv(
        "WHISPER_LOCAL_MODEL_PATH",
        str(Path(__file__).resolve().parent / "models" / "ggml-small.bin"),
    )
    local_language = os.getenv("WHISPER_LOCAL_LANGUAGE", "en")

    client: Optional[object] = None

    app = DictationMenuBarApp(
        backend=backend,
        client=client,
        model=model,
        local_model_path=local_model_path,
        language=local_language,
    )
    app.run()


if __name__ == "__main__":
    main()
