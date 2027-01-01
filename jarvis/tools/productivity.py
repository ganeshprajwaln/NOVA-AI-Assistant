from __future__ import annotations

import json
import re
import threading
import time
import uuid
from datetime import datetime, timedelta
from typing import Callable, Dict, List, Optional

from jarvis.config import DATA_DIR

NOTES_PATH = DATA_DIR / "notes.json"
REMINDERS_PATH = DATA_DIR / "reminders.json"

_DURATION_RE = re.compile(
    r"(\d+(?:\.\d+)?)\s*(hours?|hrs?|h|minutes?|mins?|m|seconds?|secs?|s)\b",
    re.IGNORECASE,
)
_CLOCK_RE = re.compile(
    r"\b(\d{1,2})(?::(\d{2}))?\s*(am|pm)?\b",
    re.IGNORECASE,
)


def parse_duration_seconds(text: str) -> Optional[int]:
    """Parse phrases like '10 minutes', '1 hour 20 min', '45 seconds', '1m 30s'."""
    s = (text or "").strip().lower()
    if not s:
        return None
    total = 0.0
    found = False
    for num_str, unit in _DURATION_RE.findall(s):
        found = True
        val = float(num_str)
        u = unit[0].lower()
        if u == "h":
            total += val * 3600
        elif u == "m":
            total += val * 60
        else:
            total += val
    if not found:
        if s.isdigit():
            return max(1, int(s) * 60)
        return None
    return max(1, int(round(total)))


def parse_reminder_time(when: str) -> Optional[datetime]:
    """Parse relative ('in 30 minutes') or clock ('at 5:30 pm', '17:45') reminder times."""
    raw = (when or "").strip().lower()
    if not raw:
        return None
    now = datetime.now()

    if raw.startswith("in ") or _DURATION_RE.search(raw):
        dur = parse_duration_seconds(raw)
        if dur:
            return now + timedelta(seconds=dur)

    m = _CLOCK_RE.search(raw)
    if m:
        hour = int(m.group(1))
        minute = int(m.group(2) or "0")
        meridiem = (m.group(3) or "").lower()
        if meridiem == "pm" and hour < 12:
            hour += 12
        elif meridiem == "am" and hour == 12:
            hour = 0
        if not (0 <= hour <= 23 and 0 <= minute <= 59):
            return None
        target = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
        if target <= now:
            target += timedelta(days=1)
        return target
    return None


def _format_duration(seconds: int) -> str:
    seconds = max(0, int(seconds))
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    parts = []
    if h:
        parts.append(f"{h}h")
    if m:
        parts.append(f"{m}m")
    if s or not parts:
        parts.append(f"{s}s")
    return " ".join(parts)


class ProductivityManager:
    """Manages persistent notes, reminders, and countdown timers with background alert firing."""

    def __init__(self, on_alert: Optional[Callable[[str, str], None]] = None) -> None:
        self.on_alert = on_alert
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._items: List[Dict[str, object]] = self._load_json(REMINDERS_PATH)
        self._notes: List[Dict[str, object]] = self._load_json(NOTES_PATH)
        self._thread = threading.Thread(target=self._ticker, daemon=True)
        self._thread.start()

    def set_alert_callback(self, cb: Callable[[str, str], None]) -> None:
        self.on_alert = cb

    def stop(self) -> None:
        self._stop.set()

    def _load_json(self, path) -> List[Dict[str, object]]:
        try:
            if path.exists():
                data = json.loads(path.read_text(encoding="utf-8"))
                if isinstance(data, list):
                    return data
        except Exception:
            pass
        return []

    def _save_json(self, path, data: List[Dict[str, object]]) -> None:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, indent=2), encoding="utf-8")

    def _ticker(self) -> None:
        while not self._stop.is_set():
            now_ts = time.time()
            fired: List[Dict[str, object]] = []
            with self._lock:
                remaining: List[Dict[str, object]] = []
                for item in self._items:
                    if float(item.get("due_ts", 0)) <= now_ts:
                        fired.append(item)
                    else:
                        remaining.append(item)
                if fired:
                    self._items = remaining
                    self._save_json(REMINDERS_PATH, self._items)

            for item in fired:
                kind = str(item.get("kind", "timer"))
                label = str(item.get("label", "Timer"))
                if kind == "reminder":
                    msg = f"Reminder: {label}"
                else:
                    msg = f"Timer finished: {label}."
                if self.on_alert:
                    try:
                        self.on_alert(kind, msg)
                    except Exception:
                        pass

            self._stop.wait(0.8)

    # ---------- Timers & Reminders ----------

    def set_timer(self, duration: str, label: str = "Timer") -> str:
        secs = parse_duration_seconds(duration)
        if not secs:
            return f"Couldn't understand timer duration '{duration}'. Try something like '5 minutes' or '30 seconds'."
        clean_label = (label or "Timer").strip() or "Timer"
        entry = {
            "id": uuid.uuid4().hex[:6],
            "kind": "timer",
            "label": clean_label,
            "due_ts": time.time() + secs,
            "created_at": datetime.now().isoformat(timespec="seconds"),
        }
        with self._lock:
            self._items.append(entry)
            self._save_json(REMINDERS_PATH, self._items)
        return f"Timer '{clean_label}' set for {_format_duration(secs)}."

    def set_reminder(self, message: str, when: str) -> str:
        msg = (message or "").strip()
        if not msg:
            return "Please tell me what you want to be reminded about."
        target = parse_reminder_time(when)
        if target is None:
            return f"Couldn't understand reminder time '{when}'. Try 'in 30 minutes' or 'at 5:30 pm'."
        entry = {
            "id": uuid.uuid4().hex[:6],
            "kind": "reminder",
            "label": msg,
            "due_ts": target.timestamp(),
            "created_at": datetime.now().isoformat(timespec="seconds"),
        }
        with self._lock:
            self._items.append(entry)
            self._save_json(REMINDERS_PATH, self._items)
        when_str = target.strftime("%I:%M %p").lstrip("0")
        return f"Reminder set for {when_str}: {msg}."

    def list_timers(self) -> str:
        now_ts = time.time()
        with self._lock:
            if not self._items:
                return "You have no active timers or reminders."
            lines = []
            for item in sorted(self._items, key=lambda x: float(x.get("due_ts", 0))):
                kind = str(item.get("kind", "timer")).title()
                label = str(item.get("label", ""))
                rem = max(0, int(float(item.get("due_ts", 0)) - now_ts))
                lines.append(f"{kind} '{label}' (in {_format_duration(rem)}, id {item['id']})")
        return "Active: " + "; ".join(lines)

    def cancel_timer(self, label_or_id: str) -> str:
        q = (label_or_id or "").strip().lower()
        with self._lock:
            if not self._items:
                return "No active timers or reminders to cancel."
            if q in {"all", "everything"}:
                count = len(self._items)
                self._items.clear()
                self._save_json(REMINDERS_PATH, self._items)
                return f"Cancelled all {count} timer(s) and reminder(s)."
            kept = []
            removed = []
            for item in self._items:
                if q == str(item.get("id", "")).lower() or (q and q in str(item.get("label", "")).lower()):
                    removed.append(item)
                else:
                    kept.append(item)
            if not removed:
                return f"Couldn't find an active timer or reminder matching '{label_or_id}'."
            self._items = kept
            self._save_json(REMINDERS_PATH, self._items)
        return f"Cancelled {len(removed)} item(s): {', '.join(str(x['label']) for x in removed)}."

    # ---------- Notes ----------

    def save_note(self, text: str, title: str = "") -> str:
        body = (text or "").strip()
        if not body:
            return "Please provide the note text to save."
        note = {
            "id": uuid.uuid4().hex[:6],
            "title": (title or "").strip(),
            "text": body,
            "created_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
        }
        with self._lock:
            self._notes.append(note)
            self._save_json(NOTES_PATH, self._notes)
        label = f"'{note['title']}'" if note["title"] else f"note {note['id']}"
        return f"Saved {label}: {body}"

    def list_notes(self) -> str:
        with self._lock:
            if not self._notes:
                return "You don't have any saved notes yet."
            recent = self._notes[-10:]
            parts = []
            for n in recent:
                head = f"{n['title']}: " if n.get("title") else ""
                parts.append(f"[{n['id']}] {head}{n['text']}")
        return f"Your notes ({len(self._notes)} total): " + " | ".join(parts)

    def delete_note(self, query_or_id: str) -> str:
        q = (query_or_id or "").strip().lower()
        if not q:
            return "Please specify which note to delete."
        with self._lock:
            if not self._notes:
                return "You have no saved notes to delete."
            if q == "all":
                count = len(self._notes)
                self._notes.clear()
                self._save_json(NOTES_PATH, self._notes)
                return f"Deleted all {count} notes."
            kept = []
            removed = []
            for n in self._notes:
                hay = f"{n.get('id', '')} {n.get('title', '')} {n.get('text', '')}".lower()
                if q == str(n.get("id", "")).lower() or q in hay:
                    removed.append(n)
                else:
                    kept.append(n)
            if not removed:
                return f"No note matched '{query_or_id}'."
            self._notes = kept
            self._save_json(NOTES_PATH, self._notes)
        return f"Deleted {len(removed)} note(s)."
