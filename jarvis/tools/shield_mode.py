from __future__ import annotations

from typing import Callable, Optional


class ShieldModeManager:
    """One-command Gaming/Focus Shield: engages overlay, mutes notification reader, optional ambience."""

    def __init__(
        self,
        on_overlay: Optional[Callable[[bool], None]] = None,
        notification_watcher=None,
        ambience=None,
    ) -> None:
        self.on_overlay = on_overlay
        self.notification_watcher = notification_watcher
        self.ambience = ambience
        self.active = False
        self._prev_notif = False
        self._mode_name = ""

    def engage(self, mode: str = "gaming") -> str:
        clean = (mode or "gaming").strip().lower()
        if self.active:
            return f"{self._mode_name.title()} shield is already engaged, sir."
        self._mode_name = clean
        if self.notification_watcher is not None:
            self._prev_notif = bool(getattr(self.notification_watcher, "enabled", False))
            self.notification_watcher.enabled = False
        if self.on_overlay is not None:
            self.on_overlay(True)
        if clean == "focus" and self.ambience is not None:
            self.ambience.start("arc_hum", volume=0.30)
        self.active = True
        return f"{clean.title()} shield engaged, sir. HUD on and distractions silenced."

    def disengage(self) -> str:
        if not self.active:
            return "Shield mode isn't active."
        prev_mode = self._mode_name
        if self.notification_watcher is not None:
            self.notification_watcher.enabled = self._prev_notif
        if self.on_overlay is not None:
            self.on_overlay(False)
        if prev_mode == "focus" and self.ambience is not None and self.ambience.is_playing:
            self.ambience.stop()
        self.active = False
        self._mode_name = ""
        return f"{prev_mode.title()} shield disengaged. Normal settings restored."
