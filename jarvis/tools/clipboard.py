from __future__ import annotations

import ctypes
import time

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


def read_clipboard() -> str:
    try:
        import win32clipboard
        import win32con

        win32clipboard.OpenClipboard()
        try:
            if win32clipboard.IsClipboardFormatAvailable(win32con.CF_UNICODETEXT):
                data = win32clipboard.GetClipboardData(win32con.CF_UNICODETEXT)
                text = (data or "").strip()
                if not text:
                    return "Your clipboard is empty."
                preview = text if len(text) <= 400 else text[:400] + "..."
                return f"Clipboard contents: {preview}"
            return "Your clipboard doesn't contain text."
        finally:
            win32clipboard.CloseClipboard()
    except Exception as exc:
        return f"Couldn't read clipboard: {exc}"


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


def _send_unicode_char(ch: str) -> None:
    user32 = ctypes.windll.user32
    code = ord(ch)
    if ch == "\n":
        # Send Enter key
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
