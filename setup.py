from setuptools import setup

APP = ["launcher_app.py"]
DATA_FILES = [
    (".", [".env.example"]),
]

OPTIONS = {
    "argv_emulation": False,
    "plist": {
        "CFBundleName": "Whisper Dictation",
        "CFBundleDisplayName": "Whisper Dictation",
        "CFBundleIdentifier": "com.sanidhy.whisperdictation",
        "CFBundleVersion": "0.1.0",
        "CFBundleShortVersionString": "0.1.0",
        "LSUIElement": True,
        "NSMicrophoneUsageDescription": "This app needs microphone access for dictation.",
    },
    "packages": [],
    "includes": ["_cffi_backend"],
}

setup(
    app=APP,
    name="Whisper Dictation",
    data_files=DATA_FILES,
    options={"py2app": OPTIONS},
    setup_requires=["py2app"],
)
