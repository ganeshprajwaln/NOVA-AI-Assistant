from __future__ import annotations

import sqlite3
import threading
import time
from datetime import date, timedelta
from typing import List, Tuple

import psutil

from jarvis.config import DATA_DIR

SCREEN_TIME_DB = DATA_DIR / "screen_time.db"
_INTERVAL_S = 5.0


def _active_process_name() -> str:
    try:
        import win32gui
        import win32process

        hwnd = win32gui.GetForegroundWindow()
        if not hwnd:
            return ""
        _, pid = win32process.GetWindowThreadProcessId(hwnd)
        if not pid:
            return ""
        return (psutil.Process(pid).name() or "").removesuffix(".exe").strip()
    except Exception:
        return ""


def _fmt_mins(seconds: float) -> str:
    mins = int(round(seconds / 60.0))
    if mins < 1:
        return f"{int(seconds)}s"
    h, m = divmod(mins, 60)
    if h:
        return f"{h}h {m}m"
    return f"{m}m"


class ScreenTimeTracker:
    """100% local SQLite foreground app usage tracker (never leaves your PC)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.enabled = True
        self._init_db()

    def _init_db(self) -> None:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(SCREEN_TIME_DB) as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS usage (
                    day TEXT NOT NULL,
                    app TEXT NOT NULL,
                    seconds REAL NOT NULL DEFAULT 0,
                    PRIMARY KEY (day, app)
                )
                """
            )
            conn.commit()

    def _add_seconds(self, app: str, seconds: float, day_str: str | None = None) -> None:
        if not app:
            return
        day = day_str or date.today().isoformat()
        with self._lock:
            with sqlite3.connect(SCREEN_TIME_DB) as conn:
                conn.execute(
                    """
                    INSERT INTO usage(day, app, seconds) VALUES(?, ?, ?)
                    ON CONFLICT(day, app) DO UPDATE SET seconds = seconds + excluded.seconds
                    """,
                    (day, app, float(seconds)),
                )
                conn.commit()

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def _loop(self) -> None:
        while not self._stop.is_set():
            if self.enabled:
                app = _active_process_name()
                if app and app.lower() not in {"idle", "lockapp", "searchhost", "explorer"}:
                    self._add_seconds(app, _INTERVAL_S)
            self._stop.wait(_INTERVAL_S)

    def top_apps(self, days: int = 1, limit: int = 5) -> List[Tuple[str, float]]:
        since = (date.today() - timedelta(days=max(0, int(days) - 1))).isoformat()
        with self._lock:
            with sqlite3.connect(SCREEN_TIME_DB) as conn:
                rows = conn.execute(
                    """
                    SELECT app, SUM(seconds) as total
                    FROM usage
                    WHERE day >= ?
                    GROUP BY app
                    ORDER BY total DESC
                    LIMIT ?
                    """,
                    (since, max(1, int(limit))),
                ).fetchall()
        return [(str(a), float(s)) for a, s in rows]

    def summary(self, days: int = 1) -> str:
        rows = self.top_apps(days=days, limit=5)
        label = "today" if days <= 1 else f"last {days} days"
        if not rows:
            return f"No screen time recorded for {label} yet."
        parts = [f"{app} ({_fmt_mins(secs)})" for app, secs in rows]
        return f"Top apps {label}: " + ", ".join(parts) + "."

    def app_usage(self, query: str, days: int = 1) -> str:
        q = (query or "").strip().lower()
        if not q:
            return self.summary(days)
        since = (date.today() - timedelta(days=max(0, int(days) - 1))).isoformat()
        with self._lock:
            with sqlite3.connect(SCREEN_TIME_DB) as conn:
                rows = conn.execute(
                    "SELECT app, SUM(seconds) FROM usage WHERE day >= ? AND LOWER(app) LIKE ? GROUP BY app",
                    (since, f"%{q}%"),
                ).fetchall()
        if not rows:
            return f"No recorded time for '{query}' yet."
        total = sum(float(s) for _, s in rows)
        return f"You used {rows[0][0]} for {_fmt_mins(total)} {'today' if days <= 1 else f'over the last {days} days'}."
