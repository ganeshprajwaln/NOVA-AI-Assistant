from __future__ import annotations

import json
import sqlite3
import subprocess
import tempfile
import threading
import time
from datetime import datetime
from pathlib import Path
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

_PS_OCR_SCRIPT = r"""
param([string]$ImgPath)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Runtime.WindowsRuntime | Out-Null
[Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType = WindowsRuntime] | Out-Null
[Windows.Graphics.Imaging.BitmapDecoder, Windows.Foundation, ContentType = WindowsRuntime] | Out-Null
[Windows.Storage.StorageFile, Windows.Storage, ContentType = WindowsRuntime] | Out-Null
$asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
})[0]
Function Await($op, $type) {
    $netTask = $asTaskGeneric.MakeGenericMethod($type).Invoke($null, @($op))
    $netTask.Wait(6000) | Out-Null
    return $netTask.Result
}
$file = Await ([Windows.Storage.StorageFile]::GetFileFromPathAsync($ImgPath)) ([Windows.Storage.StorageFile])
$stream = Await ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
$decoder = Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
$bitmap = Await ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
$engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
if ($null -eq $engine) { Write-Output ''; exit 0 }
$result = Await ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
$stream.Dispose()
Write-Output $result.Text
"""


def run_windows_ocr_on_screen(max_chars: int = 1200) -> str:
    """Capture the current screen locally and extract visible text via offline Windows OCR."""
    tmp_path: Path | None = None
    try:
        from PIL import ImageGrab

        img = ImageGrab.grab()
        if img.width > 1600:
            ratio = 1600 / img.width
            img = img.resize((1600, int(img.height * ratio)))
        fd, raw_path = tempfile.mkstemp(suffix=".png")
        try:
            import os

            os.close(fd)
        except Exception:
            pass
        tmp_path = Path(raw_path)
        img.save(str(tmp_path), "PNG")

        res = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", _PS_OCR_SCRIPT, "-ImgPath", str(tmp_path)],
            capture_output=True,
            text=True,
            timeout=12,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        text = " ".join((res.stdout or "").split())
        if max_chars > 0 and len(text) > max_chars:
            text = text[:max_chars].rstrip() + "…"
        return text
    except Exception:
        return ""
    finally:
        if tmp_path is not None:
            try:
                tmp_path.unlink(missing_ok=True)
            except Exception:
                pass


def ocr_screen_now() -> str:
    text = run_windows_ocr_on_screen(max_chars=450)
    if not text:
        return "Couldn't detect readable text on screen right now."
    return f"On screen: {text}"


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
    """Opt-in private local log of active window titles + optional offline Windows OCR text."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._last_title = ""
        self._last_ocr_ts = 0.0
        self.enabled = False
        self.ocr_enabled = False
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
                    title TEXT NOT NULL,
                    ocr_text TEXT NOT NULL DEFAULT ''
                )
                """
            )
            # Safe migration for existing DBs created before ocr_text existed
            cols = {row[1] for row in conn.execute("PRAGMA table_info(seen)").fetchall()}
            if "ocr_text" not in cols:
                conn.execute("ALTER TABLE seen ADD COLUMN ocr_text TEXT NOT NULL DEFAULT ''")
            conn.commit()

    def record(self, app: str, title: str, ocr_text: str = "") -> None:
        clean = (title or "").strip()
        if not clean:
            return
        if any(bad in clean.lower() for bad in _SKIP_KEYWORDS):
            return
        clean_ocr = " ".join((ocr_text or "").split())[:1000]
        if clean == self._last_title and not clean_ocr:
            return
        self._last_title = clean
        now = time.time()
        lbl = datetime.now().strftime("%Y-%m-%d %H:%M")
        with self._lock:
            with sqlite3.connect(WINDOW_MEMORY_DB) as conn:
                conn.execute(
                    "INSERT INTO seen(ts, time_label, app, title, ocr_text) VALUES(?, ?, ?, ?, ?)",
                    (now, lbl, app or "App", clean, clean_ocr),
                )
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
                    ocr_txt = ""
                    now = time.monotonic()
                    if self.ocr_enabled and (now - self._last_ocr_ts) >= 20.0:
                        self._last_ocr_ts = now
                        ocr_txt = run_windows_ocr_on_screen(max_chars=900)
                    self.record(app, title, ocr_text=ocr_txt)
            self._stop.wait(6.0)

    def search(self, query: str = "", limit: int = 5) -> str:
        q = (query or "").strip().lower()
        with self._lock:
            with sqlite3.connect(WINDOW_MEMORY_DB) as conn:
                if q:
                    rows = conn.execute(
                        """
                        SELECT time_label, app, title, ocr_text FROM seen
                        WHERE LOWER(title) LIKE ? OR LOWER(app) LIKE ? OR LOWER(ocr_text) LIKE ?
                        ORDER BY id DESC LIMIT ?
                        """,
                        (f"%{q}%", f"%{q}%", f"%{q}%", max(1, int(limit))),
                    ).fetchall()
                else:
                    rows = conn.execute(
                        "SELECT time_label, app, title, ocr_text FROM seen ORDER BY id DESC LIMIT ?",
                        (max(1, int(limit)),),
                    ).fetchall()
        if not rows:
            return f"No screen memory matched '{query}'." if q else "No screen memory logged yet."
        parts = []
        for lbl, app, title, ocr_txt in rows:
            match_note = ""
            if q and ocr_txt and q in str(ocr_txt).lower() and q not in str(title).lower():
                pos = str(ocr_txt).lower().find(q)
                frag = str(ocr_txt)[max(0, pos - 18) : pos + len(q) + 28].strip()
                match_note = f" ['…{frag}…']"
            parts.append(f"{app}: {str(title)[:40]}{match_note} ({lbl[-5:]})")
        return "Recently seen: " + " | ".join(parts) + "."

    def clear(self) -> str:
        with self._lock:
            with sqlite3.connect(WINDOW_MEMORY_DB) as conn:
                conn.execute("DELETE FROM seen")
                conn.commit()
        self._last_title = ""
        return "Window and OCR memory cleared."
