from __future__ import annotations

import ctypes
import json
import threading
import time
from datetime import datetime
from typing import Callable, Dict, List, Optional

from jarvis.config import DATA_DIR

CLIP_HISTORY_PATH = DATA_DIR / "clipboard_history.json"
MAX_HISTORY = 30
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_UNICODE = 0x0004
INPUT_KEYBOARD = 1


class _KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", ctypes.c_ushort),
        ("wScan", ctypes.c_ushort),
        ("dwFlags", ctypes.c_ulong),
        ("time", ctypes.c_ulong),
        ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong)),
    ]


class _INPUT_UNION(ctypes.Union):
    _fields_ = [("ki", _KEYBDINPUT)]


class _INPUT(ctypes.Structure):
    _fields_ = [("type", ctypes.c_ulong), ("union", _INPUT_UNION)]


def read_clipboard_raw() -> str:
    try:
        import win32clipboard
        import win32con

        win32clipboard.OpenClipboard()
        try:
            if win32clipboard.IsClipboardFormatAvailable(win32con.CF_UNICODETEXT):
                data = win32clipboard.GetClipboardData(win32con.CF_UNICODETEXT)
                return str(data or "")
            return ""
        finally:
            win32clipboard.CloseClipboard()
    except Exception:
        return ""


def read_clipboard() -> str:
    text = read_clipboard_raw().strip()
    if not text:
        return "Your clipboard is empty."
    preview = text if len(text) <= 400 else text[:400] + "..."
    return f"Clipboard contents: {preview}"


def write_clipboard(text: str) -> str:
    content = str(text or "")
    if not content:
        return "Nothing provided to copy to the clipboard."
    try:
        import win32clipboard
        import win32con

        win32clipboard.OpenClipboard()
        try:
            win32clipboard.EmptyClipboard()
            win32clipboard.SetClipboardData(win32con.CF_UNICODETEXT, content)
        finally:
            win32clipboard.CloseClipboard()
        preview = content if len(content) <= 80 else content[:80] + "..."
        return f"Copied to clipboard: {preview}"
    except Exception as exc:
        return f"Couldn't write to clipboard: {exc}"


class ClipboardHistoryManager:
    """Rolling persistent clipboard history backed by zero-CPU sequence-number polling."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._last_seq = -1
        self._items: List[Dict[str, str]] = self._load()

    def _load(self) -> List[Dict[str, str]]:
        try:
            if CLIP_HISTORY_PATH.exists():
                data = json.loads(CLIP_HISTORY_PATH.read_text(encoding="utf-8"))
                if isinstance(data, list):
                    return data[:MAX_HISTORY]
        except Exception:
            pass
        return []

    def _save(self) -> None:
        try:
            DATA_DIR.mkdir(parents=True, exist_ok=True)
            CLIP_HISTORY_PATH.write_text(json.dumps(self._items[:MAX_HISTORY], indent=2), encoding="utf-8")
        except Exception:
            pass

    def push(self, text: str) -> None:
        clean = (text or "").strip()
        if not clean or len(clean) > 10000:
            return
        with self._lock:
            if self._items and self._items[0].get("text") == clean:
                return
            self._items = [x for x in self._items if x.get("text") != clean]
            self._items.insert(0, {"text": clean, "time": datetime.now().strftime("%H:%M")})
            self._items = self._items[:MAX_HISTORY]
            self._save()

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
            try:
                seq = int(ctypes.windll.user32.GetClipboardSequenceNumber())
                if seq != self._last_seq:
                    self._last_seq = seq
                    text = read_clipboard_raw()
                    if text:
                        self.push(text)
            except Exception:
                pass
            self._stop.wait(1.2)

    def items(self, limit: int = 10) -> List[Dict[str, str]]:
        with self._lock:
            return list(self._items[: max(1, int(limit))])

    def list_history(self, limit: int = 6) -> str:
        rows = self.items(limit)
        if not rows:
            return "Clipboard history is empty."
        parts = []
        for idx, row in enumerate(rows, 1):
            snippet = " ".join(row.get("text", "").split())
            if len(snippet) > 42:
                snippet = snippet[:39] + "…"
            parts.append(f"#{idx}: {snippet}")
        return "Recent copies: " + " | ".join(parts)

    def restore_item(self, index: int = 1, paste_now: bool = False) -> str:
        rows = self.items(MAX_HISTORY)
        if not rows:
            return "Clipboard history is empty."
        i = max(1, min(len(rows), int(index))) - 1
        text = rows[i].get("text", "")
        res = write_clipboard(text)
        if paste_now and res.startswith("Copied"):
            try:
                time.sleep(0.12)
                u32 = ctypes.windll.user32
                u32.keybd_event(0x11, 0, 0, 0)  # Ctrl down
                u32.keybd_event(0x56, 0, 0, 0)  # V down
                time.sleep(0.02)
                u32.keybd_event(0x56, 0, KEYEVENTF_KEYUP, 0)
                u32.keybd_event(0x11, 0, KEYEVENTF_KEYUP, 0)
                return f"Pasted item #{i + 1} from clipboard history."
            except Exception:
                pass
        return f"Restored item #{i + 1} to clipboard."

    def clear(self) -> str:
        with self._lock:
            self._items.clear()
            self._save()
        return "Clipboard history cleared."


def clipboard_ai_action(
    action: str,
    llm_ask: Optional[Callable[[str], str]] = None,
    target_language: str = "English",
) -> str:
    """Run an AI transformation (summarize, fix_grammar, translate, explain, bullets) on clipboard text."""
    text = read_clipboard_raw().strip()
    if not text:
        return "Your clipboard is empty."
    if llm_ask is None:
        return "No AI model is connected to process your clipboard."
    act = (action or "summarize").strip().lower().replace("-", "_").replace(" ", "_")
    clipped = text[:3500]
    prompts = {
        "summarize": f"Summarize this text in 1-2 crisp sentences with zero markdown:\n\n{clipped}",
        "fix_grammar": f"Rewrite this text fixing grammar and clarity, returning ONLY the corrected text:\n\n{clipped}",
        "grammar": f"Rewrite this text fixing grammar and clarity, returning ONLY the corrected text:\n\n{clipped}",
        "translate": f"Translate this text to {target_language}, returning ONLY the translation:\n\n{clipped}",
        "explain": f"Explain this text simply in 1-2 short sentences:\n\n{clipped}",
        "bullet_points": f"Convert this text into concise bullet points:\n\n{clipped}",
        "bullets": f"Convert this text into concise bullet points:\n\n{clipped}",
    }
    prompt = prompts.get(act, f"{action}: \n\n{clipped}")
    try:
        out = (llm_ask(prompt) or "").strip()
        if not out:
            return "Couldn't generate a result for your clipboard text."
        if act in {"fix_grammar", "grammar", "translate", "bullet_points", "bullets"}:
            write_clipboard(out)
        preview = out if len(out) <= 240 else out[:237].rstrip() + "…"
        note = " (copied to clipboard)" if act in {"fix_grammar", "grammar", "translate", "bullet_points", "bullets"} else ""
        return f"{preview}{note}"
    except Exception as exc:
        return f"Clipboard AI action failed: {exc}"


def _send_unicode_char(ch: str) -> None:
    user32 = ctypes.windll.user32
    code = ord(ch)
    if ch == "\n":
        down = _INPUT(INPUT_KEYBOARD, _INPUT_UNION(ki=_KEYBDINPUT(0x0D, 0, 0, 0, None)))
        up = _INPUT(INPUT_KEYBOARD, _INPUT_UNION(ki=_KEYBDINPUT(0x0D, 0, KEYEVENTF_KEYUP, 0, None)))
    else:
        down = _INPUT(INPUT_KEYBOARD, _INPUT_UNION(ki=_KEYBDINPUT(0, code, KEYEVENTF_UNICODE, 0, None)))
        up = _INPUT(
            INPUT_KEYBOARD,
            _INPUT_UNION(ki=_KEYBDINPUT(0, code, KEYEVENTF_UNICODE | KEYEVENTF_KEYUP, 0, None)),
        )
    user32.SendInput(1, ctypes.byref(down), ctypes.sizeof(_INPUT))
    user32.SendInput(1, ctypes.byref(up), ctypes.sizeof(_INPUT))


def type_text(text: str) -> str:
    content = str(text or "")
    if not content:
        return "Please tell me what text to type."
    if len(content) > 1000:
        content = content[:1000]
    try:
        time.sleep(0.15)
        for ch in content:
            if ch == "\r":
                continue
            _send_unicode_char(ch)
            time.sleep(0.005)
        return f"Typed {len(content)} character(s) into the active window."
    except Exception as exc:
        return f"Couldn't type text: {exc}"
