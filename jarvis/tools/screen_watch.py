from __future__ import annotations

import base64
import io
import threading
from typing import Callable, Optional

from PIL import Image, ImageGrab

from jarvis.config import JarvisConfig


class ScreenWatcher:
    """Opt-in background screen monitor that alerts once when a user-requested condition appears."""

    def __init__(
        self,
        config: JarvisConfig,
        on_alert: Optional[Callable[[str], None]] = None,
    ) -> None:
        self.config = config
        self.on_alert = on_alert
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._condition = ""

    def update_config(self, config: JarvisConfig) -> None:
        self.config = config

    @property
    def active_condition(self) -> str:
        return self._condition if (self._thread and self._thread.is_alive()) else ""

    def start_watching(self, condition: str, interval_seconds: int = 10) -> str:
        cond = (condition or "").strip()
        if not cond:
            return "Tell me what to watch for on your screen, sir."
        self.stop_watching()
        self._condition = cond
        self._stop_event.clear()
        interval = max(5, min(60, int(interval_seconds)))
        self._thread = threading.Thread(target=self._loop, args=(cond, interval), daemon=True)
        self._thread.start()
        return f"Watching your screen for: {cond}."

    def stop_watching(self) -> str:
        was_running = bool(self._thread and self._thread.is_alive())
        self._stop_event.set()
        self._condition = ""
        self._thread = None
        return "Screen watch stopped, sir." if was_running else "No screen watch is active."

    def _loop(self, condition: str, interval: int) -> None:
        from jarvis.core.gemini_client import GeminiClient, resolve_gemini_key

        max_checks = 90  # auto-expire safely (e.g. ~15 min at 10s interval)
        for _ in range(max_checks):
            if self._stop_event.wait(interval):
                return
            if not resolve_gemini_key(self.config.gemini_api_key):
                return
            try:
                img = ImageGrab.grab()
                max_w = 1024
                if img.width > max_w:
                    ratio = max_w / float(img.width)
                    img = img.resize((max_w, int(img.height * ratio)), Image.Resampling.LANCZOS)
                buf = io.BytesIO()
                img.convert("RGB").save(buf, format="JPEG", quality=70)
                b64 = base64.b64encode(buf.getvalue()).decode("ascii")

                gc = GeminiClient(self.config.gemini_api_key, self.config.gemini_model)
                prompt = (
                    f"Is this condition currently TRUE and visibly happening on screen: '{condition}'? "
                    "Answer strictly YES or NO followed by a tiny 5-word note."
                )
                reply = gc.generate_vision_text(prompt, b64, temperature=0.0, timeout=18.0)
                if reply.strip().upper().startswith("YES"):
                    if self.on_alert:
                        self.on_alert(f"Screen alert: {condition}.")
                    self._condition = ""
                    return
            except Exception:
                continue
        self._condition = ""
