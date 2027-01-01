from __future__ import annotations

import sqlite3
import threading
import time
from datetime import datetime
from typing import List, Tuple

from jarvis.config import DATA_DIR

WINDOW_MEMORY_DB = DATA_DIR / "window_memory.db"
_SKIP_KEYWORDS = (
    "incognito",
    "inprivate",
    "private browsing",
    "1password",
    "bitwarden",
    "keepass",
    "lastpass",
    "password",
    "vault",
)


def _current_window() -> Tuple[str, str]:
    try:
        import psutil
        import win32gui
        import win32process

        hwnd = win32gui.GetForegroundWindow()
        if not hwnd:
            return ("", "")
        title = (win32gui.GetWindowText(hwnd) or "").strip()
        if not title:
            return ("", "")
        low = title.lower()
        if any(bad in low for bad in _SKIP_KEYWORDS):
            return ("", "")
        _, pid = win32process.GetWindowThreadProcessId(hwnd)
        app = (psutil.Process(pid).name() or "").removesuffix(".exe").strip() if pid else ""
        return (app, title[:180])
    except Exception:
        return ("", "")


class WindowMemoryTracker:
    """Opt-in private local log of active window titles so you can ask 'what was I looking at earlier?'."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._last_title = ""
        self.enabled = False
        self._init_db()

    def _init_db(self) -> None:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(WINDOW_MEMORY_DB) as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS seen (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ts REAL NOT NULL,
                    time_label TEXT NOT NULL,
                    app TEXT NOT NULL,
                    title TEXT NOT NULL
                )
                """
            )
            conn.commit()

    def record(self, app: str, title: str) -> None:
        clean = (title or "").strip()
        if not clean or clean == self._last_title:
            return
        if any(bad in clean.lower() for bad in _SKIP_KEYWORDS):
            return
        self._last_title = clean
        now = time.time()
        lbl = datetime.now().strftime("%Y-%m-%d %H:%M")
        with self._lock:
            with sqlite3.connect(WINDOW_MEMORY_DB) as conn:
                conn.execute(
                    "INSERT INTO seen(ts, time_label, app, title) VALUES(?, ?, ?, ?)",
                    (now, lbl, app or "App", clean),
                )
                # Keep rolling 1,500 entries max
                conn.execute(
                    "DELETE FROM seen WHERE id NOT IN (SELECT id FROM seen ORDER BY id DESC LIMIT 1500)"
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
                app, title = _current_window()
                if title:
                    self.record(app, title)
            self._stop.wait(6.0)

    def search(self, query: str = "", limit: int = 5) -> str:
        q = (query or "").strip().lower()
        with self._lock:
            with sqlite3.connect(WINDOW_MEMORY_DB) as conn:
                if q:
                    rows = conn.execute(
                        """
                        SELECT time_label, app, title FROM seen
                        WHERE LOWER(title) LIKE ? OR LOWER(app) LIKE ?
                        ORDER BY id DESC LIMIT ?
                        """,
                        (f"%{q}%", f"%{q}%", max(1, int(limit))),
                    ).fetchall()
                else:
                    rows = conn.execute(
                        "SELECT time_label, app, title FROM seen ORDER BY id DESC LIMIT ?",
                        (max(1, int(limit)),),
                    ).fetchall()
        if not rows:
            return f"No window history matched '{query}'." if q else "No window memory logged yet."
        parts = [f"{app}: {str(title)[:48]} ({lbl[-5:]})" for lbl, app, title in rows]
        return "Recently seen: " + " | ".join(parts) + "."

    def clear(self) -> str:
        with self._lock:
            with sqlite3.connect(WINDOW_MEMORY_DB) as conn:
                conn.execute("DELETE FROM seen")
                conn.commit()
        self._last_title = ""
        return "Window memory cleared."
