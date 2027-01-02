from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Dict, List

import sys

if getattr(sys, "frozen", False):
    APP_DIR = Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent))
else:
    APP_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "Jarvis"
CONFIG_PATH = DATA_DIR / "config.json"
SCREENSHOT_DIR = Path.home() / "Pictures" / "Nova Screenshots"


def default_app_aliases() -> Dict[str, str]:
    return {
        "notepad": "notepad.exe",
        "calculator": "calc.exe",
        "calc": "calc.exe",
        "paint": "mspaint.exe",
        "cmd": "cmd.exe",
        "command prompt": "cmd.exe",
        "powershell": "powershell.exe",
        "terminal": "wt.exe",
        "windows terminal": "wt.exe",
        "explorer": "explorer.exe",
        "file explorer": "explorer.exe",
        "files": "explorer.exe",
        "task manager": "taskmgr.exe",
        "settings": "ms-settings:",
        "control panel": "control.exe",
        "snipping tool": "snippingtool.exe",
        "edge": "msedge.exe",
        "microsoft edge": "msedge.exe",
        "chrome": "chrome.exe",
        "google chrome": "chrome.exe",
        "firefox": "firefox.exe",
        "brave": "brave.exe",
        "vs code": "code",
        "vscode": "code",
        "visual studio code": "code",
        "spotify": "spotify:",
        "discord": "discord:",
        "word": "winword.exe",
        "excel": "excel.exe",
        "powerpoint": "powerpnt.exe",
        "bluetooth": "ms-settings:bluetooth",
        "wifi": "ms-settings:network-wifi",
        "display settings": "ms-settings:display",
        "sound settings": "ms-settings:sound",
    }


def default_url_shortcuts() -> Dict[str, str]:
    return {
        "google": "https://www.google.com",
        "youtube": "https://www.youtube.com",
        "github": "https://github.com",
        "gmail": "https://mail.google.com",
        "maps": "https://maps.google.com",
        "google maps": "https://maps.google.com",
        "reddit": "https://www.reddit.com",
        "wikipedia": "https://en.wikipedia.org",
        "netflix": "https://www.netflix.com",
        "spotify web": "https://open.spotify.com",
        "whatsapp": "https://web.whatsapp.com",
        "chatgpt": "https://chatgpt.com",
    }


@dataclass
class JarvisConfig:
    assistant_name: str = "NOVA"
    user_title: str = "sir"

    # AI Brain settings ("gemini" = hybrid smart cloud brain + local tools/voice, "ollama" = 100% offline)
    ai_provider: str = "gemini"
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash-lite"
    gemini_agent_model: str = "gemini-3.5-flash-lite"  # Fast & reliable on free tier; upgradeable in Settings
    proactive_alerts_enabled: bool = True

    # Local Ollama settings
    ollama_host: str = "http://127.0.0.1:11434"
    ollama_model: str = "qwen2.5:7b"
    vision_model: str = "qwen2.5vl:3b"
    temperature: float = 0.25
    max_history_messages: int = 16
    max_tool_steps: int = 5
    fast_path_enabled: bool = True

    # Voice settings
    tts_enabled: bool = True
    tts_engine: str = "piper"  # "piper" (neural offline) or "sapi5" (Windows built-in)
    piper_voice: str = "en_GB-alan-medium"  # British male Jarvis-style voice
    tts_voice_id: str = ""
    tts_rate: int = 185
    tts_volume: float = 0.95

    stt_model_size: str = "small.en"
    stt_max_seconds: float = 14.0
    stt_silence_seconds: float = 0.95
    stt_silence_threshold: float = 0.011

    wake_word_enabled: bool = True
    wake_word_phrase: str = "nova"
    wake_word_threshold: float = 0.52
    follow_up_enabled: bool = True
    follow_up_seconds: float = 4.5

    # Interaction & UI
    global_hotkey: str = "ctrl+space"
    ptt_enabled: bool = True
    ptt_key: str = "ralt"  # Hold Right Alt to talk, release to send instantly
    start_minimized_to_tray: bool = False
    launch_on_windows_startup: bool = False
    minimize_to_tray_on_close: bool = True
    show_notifications: bool = True
    auto_speak_responses: bool = True

    # Optional Integrations (all stored locally)
    gmail_address: str = ""
    gmail_app_password: str = ""
    calendar_ics_url: str = ""

    # Next-Gen Features
    subtitle_overlay_enabled: bool = True
    speaker_lock_enabled: bool = False
    speaker_lock_threshold: float = 0.72
    clipboard_history_enabled: bool = True
    app_triggers_enabled: bool = True
    notification_reader_enabled: bool = False
    auto_check_updates: bool = True
    auto_duck_audio: bool = False
    screen_time_enabled: bool = True
    window_memory_enabled: bool = False
    window_memory_ocr_enabled: bool = False
    phone_remote_port: int = 8765
    home_assistant_url: str = ""
    home_assistant_token: str = ""
    command_bar_hotkey: str = "alt+space"
    snip_hotkey: str = "ctrl+shift+s"
    now_playing_overlay_enabled: bool = True

    # Safety
    confirm_destructive_actions: bool = True
    confirm_by_voice: bool = True
    destructive_actions: List[str] = field(
        default_factory=lambda: [
            "shutdown",
            "restart",
            "empty_recycle_bin",
            "close_app",
            "run_shell_command",
            "kill_process",
            "delete_file",
        ]
    )

    # Custom maps
    app_aliases: Dict[str, str] = field(default_factory=default_app_aliases)
    url_shortcuts: Dict[str, str] = field(default_factory=default_url_shortcuts)

    def save(self) -> None:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        CONFIG_PATH.write_text(json.dumps(asdict(self), indent=2), encoding="utf-8")

    @classmethod
    def load(cls) -> "JarvisConfig":
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        if CONFIG_PATH.exists():
            try:
                raw = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
                defaults = asdict(cls())
                merged = {**defaults, **raw}
                # Ensure built-in alias entries still exist unless explicitly removed
                valid_fields = {f.name for f in cls.__dataclass_fields__.values()}
                filtered = {k: v for k, v in merged.items() if k in valid_fields}
                return cls(**filtered)
            except Exception:
                pass
        cfg = cls()
        cfg.save()
        return cfg
