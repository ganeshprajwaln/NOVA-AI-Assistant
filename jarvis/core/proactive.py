from __future__ import annotations

import os
import threading
import time
from typing import Callable, Dict, Optional

import psutil

from jarvis.config import JarvisConfig


class ProactiveMonitor:
    """Smart, low-noise proactive PC awareness monitor (cooldown-protected)."""

    def __init__(
        self,
        config: JarvisConfig,
        on_alert: Optional[Callable[[str], None]] = None,
    ) -> None:
        self.config = config
        self.on_alert = on_alert
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._last_alert: Dict[str, float] = {}
        self._high_cpu_streak = 0
        self._high_ram_streak = 0

    def update_config(self, config: JarvisConfig) -> None:
        self.config = config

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

    def _can_alert(self, key: str, cooldown_s: float) -> bool:
        now = time.monotonic()
        if now - self._last_alert.get(key, 0.0) >= cooldown_s:
            self._last_alert[key] = now
            return True
        return False

    def _emit(self, key: str, msg: str, cooldown_s: float = 1800.0) -> None:
        if self.on_alert and self._can_alert(key, cooldown_s):
            try:
                self.on_alert(msg)
            except Exception:
                pass

    def _top_hog(self, by: str) -> str:
        try:
            procs = []
            for p in psutil.process_iter(["name", "memory_info"]):
                try:
                    name = (p.info["name"] or "").removesuffix(".exe")
                    if name.lower() in {"system idle process", "idle", "memcompression"}:
                        continue
                    val = (p.info["memory_info"].rss or 0) if by == "ram" else p.cpu_percent(interval=None)
                    procs.append((val, name))
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    continue
            if not procs:
                return ""
            procs.sort(reverse=True)
            return procs[0][1]
        except Exception:
            return ""

    def _loop(self) -> None:
        # Initial calm settle period after boot
        if self._stop.wait(25.0):
            return

        while not self._stop.is_set():
            if not self.config.proactive_alerts_enabled:
                self._stop.wait(10.0)
                continue

            try:
                cpu = psutil.cpu_percent(interval=1.0)
                ram = psutil.virtual_memory().percent
                disk_free_gb = psutil.disk_usage(os.environ.get("SystemDrive", "C:\\") + "\\").free / (1024**3)
                batt = psutil.sensors_battery()

                if cpu >= 92.0:
                    self._high_cpu_streak += 1
                    if self._high_cpu_streak >= 3:
                        hog = self._top_hog("cpu")
                        note = f" ({hog})" if hog else ""
                        self._emit("cpu", f"Heads up, sir—CPU has been above 92%{note}.", cooldown_s=900.0)
                        self._high_cpu_streak = 0
                else:
                    self._high_cpu_streak = 0

                if ram >= 91.0:
                    self._high_ram_streak += 1
                    if self._high_ram_streak >= 3:
                        hog = self._top_hog("ram")
                        note = f" Mostly {hog}." if hog else ""
                        self._emit("ram", f"Memory is running tight at {ram:.0f}%, sir.{note}", cooldown_s=900.0)
                        self._high_ram_streak = 0
                else:
                    self._high_ram_streak = 0

                if disk_free_gb < 15.0:
                    self._emit("disk", f"Low disk space warning—only {disk_free_gb:.0f} gigs left on C drive, sir.", cooldown_s=3600.0)

                if batt is not None and not batt.power_plugged and batt.percent <= 20:
                    self._emit("battery", f"Battery is at {batt.percent:.0f}%, sir. You may want to plug in.", cooldown_s=900.0)
            except Exception:
                pass

            self._stop.wait(20.0)
