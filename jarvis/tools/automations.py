from __future__ import annotations

import json
import re
import threading
import time
import uuid
from datetime import datetime, timedelta
from typing import Callable, Dict, List, Optional

from jarvis.config import DATA_DIR

AUTOMATIONS_PATH = DATA_DIR / "automations.json"

_TIME_RE = re.compile(r"\b(\d{1,2})(?::(\d{2}))?\s*(am|pm)?\b", re.IGNORECASE)


def _next_daily_ts(hour: int, minute: int) -> float:
    now = datetime.now()
    target = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if target <= now:
        target += timedelta(days=1)
    return target.timestamp()


def _parse_clock(when: str) -> Optional[tuple[int, int, bool]]:
    low = (when or "").strip().lower()
    daily = any(w in low for w in ("every day", "everyday", "daily"))
    m = _TIME_RE.search(low)
    if not m:
        return None
    hour = int(m.group(1))
    minute = int(m.group(2) or "0")
    mer = (m.group(3) or "").lower()
    if mer == "pm" and hour < 12:
        hour += 12
    elif mer == "am" and hour == 12:
        hour = 0
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        return None
    return hour, minute, daily


class AutomationManager:
    """Reliable scheduled tasks & daily automations (e.g., 'every day at 9 am run work mode')."""

    def __init__(self, on_trigger: Optional[Callable[[str, str], None]] = None) -> None:
        self.on_trigger = on_trigger
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._tasks: List[Dict[str, object]] = self._load()
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def set_trigger_callback(self, cb: Callable[[str, str], None]) -> None:
        self.on_trigger = cb

    def stop(self) -> None:
        self._stop.set()

    def _load(self) -> List[Dict[str, object]]:
        try:
            if AUTOMATIONS_PATH.exists():
                raw = json.loads(AUTOMATIONS_PATH.read_text(encoding="utf-8"))
                if isinstance(raw, list):
                    return [t for t in raw if isinstance(t, dict)]
        except Exception:
            pass
        return []

    def _save(self) -> None:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        AUTOMATIONS_PATH.write_text(json.dumps(self._tasks, indent=2), encoding="utf-8")

    def _loop(self) -> None:
        while not self._stop.is_set():
            now_ts = time.time()
            due: List[Dict[str, object]] = []
            with self._lock:
                kept: List[Dict[str, object]] = []
                changed = False
                for task in self._tasks:
                    if float(task.get("next_ts", 0)) <= now_ts:
                        due.append(dict(task))
                        changed = True
                        if task.get("daily"):
                            task["next_ts"] = _next_daily_ts(int(task["hour"]), int(task["minute"]))
                            kept.append(task)
                    else:
                        kept.append(task)
                if changed:
                    self._tasks = kept
                    self._save()

            for task in due:
                if self.on_trigger:
                    try:
                        self.on_trigger(str(task.get("name", "Task")), str(task.get("command", "")))
                    except Exception:
                        pass

            self._stop.wait(1.0)

    def schedule(self, command: str, when: str, name: str = "") -> str:
        cmd = (command or "").strip()
        if not cmd:
            return "Tell me what command to automate, sir."
        parsed = _parse_clock(when)
        if not parsed:
            return "Give me a time like 'at 9 am' or 'every day at 8:30 pm'."
        hour, minute, daily = parsed
        next_ts = _next_daily_ts(hour, minute)
        label = (name or cmd[:28]).strip()
        entry = {
            "id": uuid.uuid4().hex[:6],
            "name": label,
            "command": cmd,
            "hour": hour,
            "minute": minute,
            "daily": daily,
            "next_ts": next_ts,
        }
        with self._lock:
            self._tasks.append(entry)
            self._save()
        t_str = datetime.fromtimestamp(next_ts).strftime("%I:%M %p").lstrip("0")
        freq = "daily " if daily else ""
        return f"Scheduled {freq}at {t_str}: {label}."

    def list_automations(self) -> str:
        with self._lock:
            if not self._tasks:
                return "No scheduled automations, sir."
            items = []
            for t in self._tasks:
                tag = "daily" if t.get("daily") else "once"
                hh, mm = int(t["hour"]), int(t["minute"])
                dt = datetime.now().replace(hour=hh, minute=mm).strftime("%I:%M %p").lstrip("0")
                items.append(f"{t['name']} ({tag} {dt})")
        return "Automations: " + "; ".join(items) + "."

    def delete_automation(self, query: str) -> str:
        q = (query or "").strip().lower()
        with self._lock:
            if not self._tasks:
                return "No scheduled automations to remove."
            if q == "all":
                n = len(self._tasks)
                self._tasks.clear()
                self._save()
                return f"Cleared {n} automation(s)."
            kept = [
                t
                for t in self._tasks
                if q != str(t.get("id", "")).lower()
                and q not in str(t.get("name", "")).lower()
                and q not in str(t.get("command", "")).lower()
            ]
            removed = len(self._tasks) - len(kept)
            if not removed:
                return f"No automation matched '{query}'."
            self._tasks = kept
            self._save()
        return f"Removed {removed} automation(s)."
