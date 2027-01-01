from __future__ import annotations

import ctypes
import ctypes.wintypes as wintypes
import threading
from typing import Callable, Optional, Tuple

WM_HOTKEY = 0x0312
WM_QUIT = 0x0012
MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000

_VK_MAP = {
    "space": 0x20,
    "enter": 0x0D,
    "return": 0x0D,
    "tab": 0x09,
    "esc": 0x1B,
    "escape": 0x1B,
    "f1": 0x70,
    "f2": 0x71,
    "f3": 0x72,
    "f4": 0x73,
    "f5": 0x74,
    "f6": 0x75,
    "f7": 0x76,
    "f8": 0x77,
    "f9": 0x78,
    "f10": 0x79,
    "f11": 0x7A,
    "f12": 0x7B,
}


def parse_hotkey(spec: str) -> Optional[Tuple[int, int]]:
    """Parse hotkey string like 'ctrl+space' or 'ctrl+shift+j' into (modifiers, vk)."""
    if not spec or not spec.strip():
        return None
    parts = [p.strip().lower() for p in spec.replace("-", "+").split("+") if p.strip()]
    mods = MOD_NOREPEAT
    vk: Optional[int] = None

    for part in parts:
        if part in {"ctrl", "control"}:
            mods |= MOD_CONTROL
        elif part == "alt":
            mods |= MOD_ALT
        elif part == "shift":
            mods |= MOD_SHIFT
        elif part in {"win", "super", "meta"}:
            mods |= MOD_WIN
        elif part in _VK_MAP:
            vk = _VK_MAP[part]
        elif len(part) == 1 and part.isalnum():
            vk = ord(part.upper())
        else:
            return None

    if vk is None:
        return None
    return mods, vk


class GlobalHotkeyListener:
    """Native Windows global hotkey listener using RegisterHotKey (no low-level hooks)."""

    def __init__(self, hotkey: str, callback: Callable[[], None]) -> None:
        self.hotkey = hotkey
        self.callback = callback
        self._thread: Optional[threading.Thread] = None
        self._thread_id: Optional[int] = None
        self._ready = threading.Event()
        self.registered = False
        self.error = ""

    def start(self) -> bool:
        self.stop()
        parsed = parse_hotkey(self.hotkey)
        if parsed is None:
            self.error = f"Invalid hotkey format: '{self.hotkey}'"
            return False

        self._ready.clear()
        self._thread = threading.Thread(target=self._run, args=parsed, daemon=True)
        self._thread.start()
        self._ready.wait(timeout=2.0)
        return self.registered

    def _run(self, mods: int, vk: int) -> None:
        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
        self._thread_id = kernel32.GetCurrentThreadId()
        hotkey_id = 1

        if not user32.RegisterHotKey(None, hotkey_id, mods, vk):
            self.registered = False
            self.error = f"Hotkey '{self.hotkey}' is already used by another app."
            self._ready.set()
            return

        self.registered = True
        self.error = ""
        self._ready.set()

        msg = wintypes.MSG()
        try:
            while True:
                res = user32.GetMessageW(ctypes.byref(msg), None, 0, 0)
                if res <= 0:
                    break
                if msg.message == WM_HOTKEY and msg.wParam == hotkey_id:
                    try:
                        self.callback()
                    except Exception:
                        pass
        finally:
            user32.UnregisterHotKey(None, hotkey_id)
            self.registered = False

    def stop(self) -> None:
        if self._thread and self._thread.is_alive() and self._thread_id:
            ctypes.windll.user32.PostThreadMessageW(self._thread_id, WM_QUIT, 0, 0)
            self._thread.join(timeout=1.0)
        self._thread = None
        self._thread_id = None
