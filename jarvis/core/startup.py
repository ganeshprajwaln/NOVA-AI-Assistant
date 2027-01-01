from __future__ import annotations

import sys
import winreg
from pathlib import Path

RUN_KEY_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
APP_VALUE_NAME = "NOVA_Local_Assistant"


def _startup_command() -> str:
    # startup.py lives at <root>/jarvis/core/startup.py
    app_root = Path(__file__).resolve().parent.parent.parent
    pythonw = app_root / ".venv" / "Scripts" / "pythonw.exe"
    launcher = app_root / "launch_nova.pyw"
    exe = str(pythonw) if pythonw.exists() else sys.executable
    return f'"{exe}" "{launcher}" --minimized'


def is_startup_enabled() -> bool:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY_PATH, 0, winreg.KEY_READ) as key:
            val, _ = winreg.QueryValueEx(key, APP_VALUE_NAME)
            return bool(val)
    except OSError:
        return False


def set_startup_enabled(enabled: bool) -> bool:
    """Enable or disable launching N.O.V.A. minimized in the tray on Windows sign-in."""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY_PATH, 0, winreg.KEY_SET_VALUE) as key:
            if enabled:
                winreg.SetValueEx(key, APP_VALUE_NAME, 0, winreg.REG_SZ, _startup_command())
            else:
                try:
                    winreg.DeleteValue(key, APP_VALUE_NAME)
                except FileNotFoundError:
                    pass
        return True
    except OSError:
        return False
