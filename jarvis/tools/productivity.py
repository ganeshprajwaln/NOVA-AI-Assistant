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
EXTRAS_PATH = DATA_DIR / "timers_extra.json"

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

    def __init__(
        self,
        on_alert: Optional[Callable[[str, str], None]] = None,
        on_timers_changed: Optional[Callable[[], None]] = None,
        defer_start: bool = False,
    ) -> None:
        self.on_alert = on_alert
        self.on_timers_changed = on_timers_changed
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._items: List[Dict[str, object]] = self._load_json(REMINDERS_PATH)
        self._notes: List[Dict[str, object]] = self._load_json(NOTES_PATH)
        self._extras: Dict[str, object] = self._load_extras()
        self._thread: Optional[threading.Thread] = None
        if not defer_start:
            self.start()

    def start(self) -> None:
        """Start the background ticker thread (safe to call once)."""
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._ticker, daemon=True)
        self._thread.start()

    def set_alert_callback(self, cb: Callable[[str, str], None]) -> None:
        self.on_alert = cb

    def set_timers_changed_callback(self, cb: Callable[[], None]) -> None:
        self.on_timers_changed = cb

    def _notify_timers_changed(self) -> None:
        if self.on_timers_changed:
            try:
                self.on_timers_changed()
            except Exception:
                pass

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

    def _load_extras(self) -> Dict[str, object]:
        try:
            if EXTRAS_PATH.exists():
                data = json.loads(EXTRAS_PATH.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    return data
        except Exception:
            pass
        return {}

    def _save_extras(self) -> None:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        EXTRAS_PATH.write_text(json.dumps(self._extras, indent=2), encoding="utf-8")

    def _ticker(self) -> None:
        first_pass = True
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

            if fired:
                self._notify_timers_changed()

            # Check Pomodoro phase transitions
            pomo_alert = self._tick_pomodoro(now_ts)
            if pomo_alert:
                self._notify_timers_changed()
                if self.on_alert:
                    try:
                        self.on_alert("pomodoro", pomo_alert)
                    except Exception:
                        pass

            for item in fired:
                kind = str(item.get("kind", "timer"))
                label = str(item.get("label", "Timer"))
                overdue = now_ts - float(item.get("due_ts", now_ts))
                if first_pass and overdue > 5.0:
                    if kind == "reminder":
                        msg = f"Missed reminder: {label}."
                    else:
                        msg = f"Timer '{label}' finished while N.O.V.A. was closed."
                elif kind == "reminder":
                    msg = f"Reminder: {label}"
                else:
                    msg = f"Timer finished: {label}."
                if self.on_alert:
                    try:
                        self.on_alert(kind, msg)
                    except Exception:
                        pass

            first_pass = False
            self._stop.wait(0.8)

    # ---------- Timers & Reminders ----------

    def set_timer(self, duration: str, label: str = "Timer", show_overlay: bool = False) -> str:
        secs = parse_duration_seconds(duration)
        if not secs:
            return f"Couldn't understand timer duration '{duration}'. Try something like '5 minutes' or '30 seconds'."
        clean_label = (label or "Timer").strip() or "Timer"
        entry = {
            "id": uuid.uuid4().hex[:6],
            "kind": "timer",
            "label": clean_label,
            "duration_seconds": secs,
            "show_overlay": bool(show_overlay),
            "due_ts": time.time() + secs,
            "created_at": datetime.now().isoformat(timespec="seconds"),
        }
        with self._lock:
            self._items.append(entry)
            self._save_json(REMINDERS_PATH, self._items)
        self._notify_timers_changed()
        suffix = " with overlay" if show_overlay else ""
        return f"Timer '{clean_label}' set for {_format_duration(secs)}{suffix}."

    def set_timer_overlay(self, timer_id: str, show_overlay: bool) -> bool:
        """Persist overlay visibility for an active timer by ID."""
        tid = (timer_id or "").strip().lower()
        updated = False
        with self._lock:
            for item in self._items:
                if str(item.get("id", "")).lower() == tid and str(item.get("kind", "timer")) == "timer":
                    item["show_overlay"] = bool(show_overlay)
                    updated = True
                    break
            if updated:
                self._save_json(REMINDERS_PATH, self._items)
        if updated:
            self._notify_timers_changed()
        return updated

    def active_timers(self, overlay_only: bool = False) -> List[Dict[str, object]]:
        """Return a snapshot of active countdown timers sorted by due time."""
        now_ts = time.time()
        with self._lock:
            out: List[Dict[str, object]] = []
            for item in self._items:
                if str(item.get("kind", "timer")) != "timer":
                    continue
                if overlay_only and not bool(item.get("show_overlay", False)):
                    continue
                due_ts = float(item.get("due_ts", 0))
                rem = max(0.0, due_ts - now_ts)
                dur = float(item.get("duration_seconds") or max(rem, 1.0))
                out.append(
                    {
                        "id": str(item.get("id", "")),
                        "label": str(item.get("label", "Timer")),
                        "due_ts": due_ts,
                        "remaining": rem,
                        "duration_seconds": dur,
                        "show_overlay": bool(item.get("show_overlay", False)),
                    }
                )
        out.sort(key=lambda x: float(x["due_ts"]))
        return out

    # ---------- Pomodoro / Focus Mode ----------

    def _tick_pomodoro(self, now_ts: float) -> Optional[str]:
        with self._lock:
            pomo = self._extras.get("pomodoro")
            if not isinstance(pomo, dict) or not pomo.get("active"):
                return None
            due_ts = float(pomo.get("due_ts", 0))
            if due_ts > now_ts:
                return None
            phase = str(pomo.get("phase", "focus"))
            work_s = int(pomo.get("work_seconds", 25 * 60))
            break_s = int(pomo.get("break_seconds", 5 * 60))
            cycles = int(pomo.get("cycles_done", 0))
            label = str(pomo.get("label", "Focus"))
            if phase == "focus":
                pomo["phase"] = "break"
                pomo["cycles_done"] = cycles + 1
                pomo["duration_seconds"] = break_s
                pomo["due_ts"] = now_ts + break_s
                msg = f"Focus session {cycles + 1} complete ({label}). Starting {break_s // 60} minute break, sir."
            else:
                pomo["phase"] = "focus"
                pomo["duration_seconds"] = work_s
                pomo["due_ts"] = now_ts + work_s
                msg = f"Break complete. Starting next {work_s // 60} minute focus session, sir."
            self._save_extras()
            return msg

    def start_pomodoro(
        self,
        work_minutes: int = 25,
        break_minutes: int = 5,
        label: str = "Focus",
        show_overlay: bool = True,
    ) -> str:
        work_m = max(1, min(180, int(work_minutes)))
        break_m = max(1, min(60, int(break_minutes)))
        clean_label = (label or "Focus").strip() or "Focus"
        with self._lock:
            self._extras["pomodoro"] = {
                "active": True,
                "phase": "focus",
                "label": clean_label,
                "work_seconds": work_m * 60,
                "break_seconds": break_m * 60,
                "duration_seconds": work_m * 60,
                "due_ts": time.time() + work_m * 60,
                "cycles_done": 0,
                "show_overlay": bool(show_overlay),
            }
            self._save_extras()
        self._notify_timers_changed()
        return f"Focus mode engaged: {work_m}m work / {break_m}m break ({clean_label})."

    def stop_pomodoro(self) -> str:
        with self._lock:
            pomo = self._extras.get("pomodoro")
            if not isinstance(pomo, dict) or not pomo.get("active"):
                return "No focus session is running."
            done = int(pomo.get("cycles_done", 0))
            self._extras.pop("pomodoro", None)
            self._save_extras()
        self._notify_timers_changed()
        return f"Focus mode ended. Completed {done} session(s)."

    def get_pomodoro_state(self) -> Optional[Dict[str, object]]:
        with self._lock:
            pomo = self._extras.get("pomodoro")
            if not isinstance(pomo, dict) or not pomo.get("active"):
                return None
            return dict(pomo)

    # ---------- Stopwatch ----------

    def start_stopwatch(self, label: str = "Stopwatch", show_overlay: bool = True) -> str:
        clean_label = (label or "Stopwatch").strip() or "Stopwatch"
        with self._lock:
            self._extras["stopwatch"] = {
                "active": True,
                "running": True,
                "label": clean_label,
                "elapsed_before": 0.0,
                "started_ts": time.time(),
                "show_overlay": bool(show_overlay),
            }
            self._save_extras()
        self._notify_timers_changed()
        return f"Stopwatch '{clean_label}' started."

    def pause_stopwatch(self) -> str:
        with self._lock:
            sw = self._extras.get("stopwatch")
            if not isinstance(sw, dict) or not sw.get("active"):
                return "No stopwatch is active."
            if not sw.get("running"):
                return "Stopwatch is already paused."
            sw["elapsed_before"] = float(sw.get("elapsed_before", 0.0)) + (time.time() - float(sw.get("started_ts", time.time())))
            sw["running"] = False
            self._save_extras()
            elapsed = float(sw["elapsed_before"])
        self._notify_timers_changed()
        return f"Stopwatch paused at {_format_duration(int(elapsed))}."

    def resume_stopwatch(self) -> str:
        with self._lock:
            sw = self._extras.get("stopwatch")
            if not isinstance(sw, dict) or not sw.get("active"):
                return self.start_stopwatch()
            if sw.get("running"):
                return "Stopwatch is already running."
            sw["started_ts"] = time.time()
            sw["running"] = True
            self._save_extras()
        self._notify_timers_changed()
        return "Stopwatch resumed."

    def stop_stopwatch(self) -> str:
        with self._lock:
            sw = self._extras.get("stopwatch")
            if not isinstance(sw, dict) or not sw.get("active"):
                return "No stopwatch is active."
            elapsed = float(sw.get("elapsed_before", 0.0))
            if sw.get("running"):
                elapsed += max(0.0, time.time() - float(sw.get("started_ts", time.time())))
            self._extras.pop("stopwatch", None)
            self._save_extras()
        self._notify_timers_changed()
        return f"Stopwatch stopped at {_format_duration(int(elapsed))}."

    def get_stopwatch_state(self) -> Optional[Dict[str, object]]:
        with self._lock:
            sw = self._extras.get("stopwatch")
            if not isinstance(sw, dict) or not sw.get("active"):
                return None
            out = dict(sw)
            elapsed = float(out.get("elapsed_before", 0.0))
            if out.get("running"):
                elapsed += max(0.0, time.time() - float(out.get("started_ts", time.time())))
            out["elapsed"] = elapsed
            return out

    def set_extra_overlay(self, kind: str, show_overlay: bool) -> bool:
        with self._lock:
            item = self._extras.get(kind)
            if not isinstance(item, dict) or not item.get("active"):
                return False
            item["show_overlay"] = bool(show_overlay)
            self._save_extras()
        self._notify_timers_changed()
        return True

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
                tag = ", overlay" if kind == "Timer" and item.get("show_overlay") else ""
                lines.append(f"{kind} '{label}' (in {_format_duration(rem)}{tag}, id {item['id']})")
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
                removed_any = True
                msg = f"Cancelled all {count} timer(s) and reminder(s)."
            else:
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
                removed_any = True
                msg = f"Cancelled {len(removed)} item(s): {', '.join(str(x['label']) for x in removed)}."
        if removed_any:
            self._notify_timers_changed()
        return msg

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
