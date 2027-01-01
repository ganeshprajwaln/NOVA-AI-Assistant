from __future__ import annotations

import ctypes
import html
import re
import time
from typing import Callable, List, Optional

import requests

from jarvis.tools.clipboard import read_clipboard_raw, write_clipboard

KEYEVENTF_KEYUP = 0x0002
_BROWSER_NAMES = ("chrome", "edge", "microsoft edge", "brave", "firefox", "opera", "vivaldi")


def _hotkey(*vks: int) -> None:
    u32 = ctypes.windll.user32
    for vk in vks:
        u32.keybd_event(vk, 0, 0, 0)
        time.sleep(0.015)
    for vk in reversed(vks):
        u32.keybd_event(vk, 0, KEYEVENTF_KEYUP, 0)
        time.sleep(0.015)


def reopen_closed_tab() -> str:
    """Reopen the last closed tab in the active browser (Ctrl+Shift+T)."""
    try:
        _hotkey(0x11, 0x10, 0x54)
        return "Reopened last closed tab."
    except Exception as exc:
        return f"Couldn't reopen tab: {exc}"


def _enum_browser_tab_controls():
    """Yield (window_handle, tab_name, element) for visible browser windows using Windows UI Automation."""
    try:
        import win32gui
        from pywinauto import Desktop
    except Exception:
        return

    matched_hwnds: List[int] = []

    def _cb(hwnd, _):
        if win32gui.IsWindowVisible(hwnd):
            title = (win32gui.GetWindowText(hwnd) or "").lower()
            if any(b in title for b in _BROWSER_NAMES):
                matched_hwnds.append(hwnd)

    win32gui.EnumWindows(_cb, None)
    desk = Desktop(backend="uia")
    for hwnd in matched_hwnds[:4]:
        try:
            win = desk.window(handle=hwnd)
            for tab in win.descendants(control_type="TabItem")[:40]:
                name = (tab.window_text() or "").strip()
                if name:
                    yield (hwnd, name, tab)
        except Exception:
            continue


def list_browser_tabs(limit: int = 10) -> str:
    tabs: List[str] = []
    for _hwnd, name, _el in _enum_browser_tab_controls():
        short = name if len(name) <= 36 else name[:33] + "…"
        if short not in tabs:
            tabs.append(short)
        if len(tabs) >= max(1, int(limit)):
            break
    if not tabs:
        return "Couldn't read browser tabs right now. Make sure a browser window is open."
    return "Open tabs: " + " | ".join(tabs) + "."


def find_browser_tab(query: str) -> str:
    q = (query or "").strip().lower()
    if not q:
        return "Tell me which tab to switch to."
    try:
        import win32gui
    except Exception:
        return "Window control unavailable."

    best = None
    for hwnd, name, el in _enum_browser_tab_controls():
        low = name.lower()
        if q in low:
            best = (hwnd, name, el)
            break
    if best is None:
        return f"Couldn't find a browser tab matching '{query}'."
    hwnd, name, el = best
    try:
        win32gui.SetForegroundWindow(hwnd)
        time.sleep(0.08)
        try:
            el.select()
        except Exception:
            el.click_input()
        short = name if len(name) <= 40 else name[:37] + "…"
        return f"Switched to '{short}'."
    except Exception as exc:
        return f"Found tab '{name}', but couldn't focus it: {exc}"


def _strip_html(raw_html: str) -> str:
    text = re.sub(r"<(script|style|noscript)[^>]*>.*?</\1>", " ", raw_html, flags=re.IGNORECASE | re.DOTALL)
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(text)
    return " ".join(text.split())


def summarize_current_page(llm_ask: Optional[Callable[[str], str]] = None) -> str:
    """Grab the URL from the active browser tab (restoring clipboard) and summarize the page."""
    if llm_ask is None:
        return "No AI model is available to summarize the webpage."
    prev_clip = read_clipboard_raw()
    url = ""
    try:
        _hotkey(0x11, 0x4C)  # Ctrl+L
        time.sleep(0.12)
        _hotkey(0x11, 0x43)  # Ctrl+C
        time.sleep(0.18)
        url = read_clipboard_raw().strip()
    finally:
        if prev_clip:
            write_clipboard(prev_clip)

    if not url.startswith(("http://", "https://")):
        return "Couldn't read a valid webpage URL from the active window."
    try:
        resp = requests.get(
            url,
            headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"},
            timeout=10.0,
        )
        resp.raise_for_status()
        body = _strip_html(resp.text)[:4500]
        if len(body) < 60:
            return f"That page ({url}) didn't expose readable text."
        prompt = f"Summarize this webpage in 2 crisp spoken sentences (no markdown, no URLs):\n\n{body}"
        summary = (llm_ask(prompt) or "").strip()
        return summary or "Couldn't generate a page summary."
    except Exception as exc:
        return f"Couldn't fetch or summarize that page: {exc}"
