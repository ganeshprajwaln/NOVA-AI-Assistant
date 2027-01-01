from __future__ import annotations

import json
import threading
import time
import uuid
from typing import Callable, Dict, List, Optional, Set

import psutil

from jarvis.config import DATA_DIR

TRIGGERS_PATH = DATA_DIR / "app_triggers.json"


class AppTriggerManager:
    """Watches running processes and fires launch/close commands automatically (e.g. Game Mode)."""

    def __init__(
        self,
        on_trigger: Optional[Callable[[str, str], None]] = None,
    ) -> None:
        self.on_trigger = on_trigger
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._rules: List[Dict[str, object]] = self._load()
        self._running_names: Set[str] = set()
        self.enabled = True

    def _load(self) -> List[Dict[str, object]]:
        try:
            if TRIGGERS_PATH.exists():
                data = json.loads(TRIGGERS_PATH.read_text(encoding="utf-8"))
                if isinstance(data, list):
                    return data
        except Exception:
            pass
        return []

    def _save(self) -> None:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        TRIGGERS_PATH.write_text(json.dumps(self._rules, indent=2), encoding="utf-8")

    def set_callback(self, cb: Callable[[str, str], None]) -> None:
        self.on_trigger = cb

    def _snapshot_procs(self) -> Set[str]:
        names: Set[str] = set()
        for p in psutil.process_iter(["name"]):
            try:
                nm = str(p.info.get("name") or "").strip().lower()
                if nm:
                    names.add(nm)
                    names.add(nm.removesuffix(".exe"))
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
        return names

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._running_names = self._snapshot_procs()
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def _loop(self) -> None:
        while not self._stop.is_set():
            if self._stop.wait(4.0):
                break
            if not self.enabled:
                continue
            try:
                current = self._snapshot_procs()
                prev = self._running_names
                self._running_names = current
                with self._lock:
                    rules = [dict(r) for r in self._rules if r.get("enabled", True)]
                for rule in rules:
                    proc = str(rule.get("process_name", "")).strip().lower()
                    if not proc:
                        continue
                    stem = proc.removesuffix(".exe")
                    was_up = proc in prev or stem in prev
                    is_up = proc in current or stem in current
                    rname = str(rule.get("name") or stem)
                    if is_up and not was_up:
                        cmd = str(rule.get("on_launch_cmd", "")).strip()
                        if cmd and self.on_trigger:
                            self.on_trigger(f"{rname} opened", cmd)
                    elif was_up and not is_up:
                        cmd = str(rule.get("on_close_cmd", "")).strip()
                        if cmd and self.on_trigger:
                            self.on_trigger(f"{rname} closed", cmd)
            except Exception:
                pass

    def add_trigger(
        self,
        process_name: str,
        on_launch_cmd: str = "",
        on_close_cmd: str = "",
        name: str = "",
    ) -> str:
        proc = (process_name or "").strip().lower()
        if not proc:
            return "Please specify the app or process name to watch."
        launch = (on_launch_cmd or "").strip()
        close = (on_close_cmd or "").strip()
        if not launch and not close:
            return "Provide at least an on-launch or on-close command."
        clean_name = (name or proc.removesuffix(".exe")).strip()
        rule = {
            "id": uuid.uuid4().hex[:6],
            "name": clean_name,
            "process_name": proc,
            "on_launch_cmd": launch,
            "on_close_cmd": close,
            "enabled": True,
        }
        with self._lock:
            self._rules = [r for r in self._rules if str(r.get("name", "")).lower() != clean_name.lower()]
            self._rules.append(rule)
            self._save()
        return f"Trigger saved for '{clean_name}'."

    def list_triggers(self) -> str:
        with self._lock:
            if not self._rules:
                return "No app auto-triggers configured."
            parts = []
            for r in self._rules:
                actions = []
                if r.get("on_launch_cmd"):
                    actions.append(f"on open: {r['on_launch_cmd']}")
                if r.get("on_close_cmd"):
                    actions.append(f"on close: {r['on_close_cmd']}")
                parts.append(f"{r['name']} ({', '.join(actions)})")
        return "App triggers: " + "; ".join(parts) + "."

    def remove_trigger(self, name_or_process: str) -> str:
        q = (name_or_process or "").strip().lower()
        if not q:
            return "Please specify which trigger to remove."
        with self._lock:
            before = len(self._rules)
            self._rules = [
                r
                for r in self._rules
                if q not in {str(r.get("id", "")).lower(), str(r.get("name", "")).lower(), str(r.get("process_name", "")).lower()}
            ]
            if len(self._rules) == before:
                return f"No trigger matched '{name_or_process}'."
            self._save()
        return f"Removed trigger '{name_or_process}'."

    def rules_snapshot(self) -> List[Dict[str, object]]:
        with self._lock:
            return [dict(r) for r in self._rules]
