from __future__ import annotations

import ctypes
import threading
import time
from typing import Callable, Optional

_PTT_VKS = {
    "ralt": 0xA5,  # Right Alt (VK_RMENU)
    "rctrl": 0xA3,  # Right Ctrl (VK_RCONTROL)
    "rshift": 0xA1,  # Right Shift
    "f8": 0x77,
    "f9": 0x78,
    "f10": 0x79,
    "capslock": 0x14,
}


class PushToTalkListener:
    """Zero-hook hold-to-talk listener (hold key to record, release to send immediately)."""

    def __init__(
        self,
        key: str = "ralt",
        on_press: Optional[Callable[[], None]] = None,
        on_release: Optional[Callable[[], None]] = None,
    ) -> None:
        self.key = (key or "ralt").strip().lower()
        self.on_press = on_press
        self.on_release = on_release
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None

    def set_key(self, key: str) -> None:
        self.key = (key or "ralt").strip().lower()

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=1.0)
        self._thread = None

    def _loop(self) -> None:
        user32 = ctypes.windll.user32
        pressed = False
        while not self._stop.is_set():
            vk = _PTT_VKS.get(self.key, 0xA5)
            down = bool(user32.GetAsyncKeyState(vk) & 0x8000)
            if down and not pressed:
                pressed = True
                if self.on_press:
                    try:
                        self.on_press()
                    except Exception:
                        pass
            elif not down and pressed:
                pressed = False
                if self.on_release:
                    try:
                        self.on_release()
                    except Exception:
                        pass
            time.sleep(0.03)
