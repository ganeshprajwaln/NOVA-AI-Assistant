from __future__ import annotations

import ctypes
import time
from typing import Dict, List, Optional

KEYEVENTF_KEYUP = 0x0002
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_RIGHTDOWN = 0x0008
MOUSEEVENTF_RIGHTUP = 0x0010
MOUSEEVENTF_MIDDLEDOWN = 0x0020
MOUSEEVENTF_MIDDLEUP = 0x0040
MOUSEEVENTF_WHEEL = 0x0800

_VK_KEYS: Dict[str, int] = {
    "ctrl": 0x11,
    "control": 0x11,
    "alt": 0x12,
    "shift": 0x10,
    "win": 0x5B,
    "super": 0x5B,
    "enter": 0x0D,
    "return": 0x0D,
    "esc": 0x1B,
    "escape": 0x1B,
    "tab": 0x09,
    "space": 0x20,
    "backspace": 0x08,
    "delete": 0x2E,
    "del": 0x2E,
    "home": 0x24,
    "end": 0x23,
    "pageup": 0x21,
    "pagedown": 0x22,
    "up": 0x26,
    "down": 0x28,
    "left": 0x25,
    "right": 0x27,
    "plus": 0xBB,
    "minus": 0xBD,
}
for _i in range(1, 13):
    _VK_KEYS[f"f{_i}"] = 0x6F + _i


def _vk_for_token(token: str) -> Optional[int]:
    t = token.strip().lower()
    if t in _VK_KEYS:
        return _VK_KEYS[t]
    if len(t) == 1 and t.isalnum():
        return ord(t.upper())
    return None


def press_hotkey(keys: str) -> str:
    raw = (keys or "").strip()
    if not raw:
        return "Please specify a key or hotkey like 'ctrl+c' or 'alt+tab'."
    parts = [p for p in raw.replace("-", "+").split("+") if p.strip()]
    vks: List[int] = []
    for p in parts:
        vk = _vk_for_token(p)
        if vk is None:
            return f"Unrecognized key '{p}' in hotkey '{raw}'."
        vks.append(vk)

    user32 = ctypes.windll.user32
    for vk in vks:
        user32.keybd_event(vk, 0, 0, 0)
        time.sleep(0.02)
    for vk in reversed(vks):
        user32.keybd_event(vk, 0, KEYEVENTF_KEYUP, 0)
        time.sleep(0.02)
    return f"Pressed {raw}."


def scroll_screen(direction: str = "down", amount: int = 4) -> str:
    d = (direction or "down").strip().lower()
    ticks = max(1, min(20, int(amount)))
    wheel_delta = 120 * ticks if d in {"up", "top"} else -120 * ticks
    ctypes.windll.user32.mouse_event(MOUSEEVENTF_WHEEL, 0, 0, wheel_delta, 0)
    return f"Scrolled {'up' if wheel_delta > 0 else 'down'}."


def mouse_click(
    button: str = "left",
    double: bool = False,
    x: Optional[int] = None,
    y: Optional[int] = None,
) -> str:
    user32 = ctypes.windll.user32
    if x is not None and y is not None:
        user32.SetCursorPos(int(x), int(y))
        time.sleep(0.03)

    b = (button or "left").strip().lower()
    if b == "right":
        down, up = MOUSEEVENTF_RIGHTDOWN, MOUSEEVENTF_RIGHTUP
    elif b == "middle":
        down, up = MOUSEEVENTF_MIDDLEDOWN, MOUSEEVENTF_MIDDLEUP
    else:
        down, up = MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP
        b = "left"

    clicks = 2 if double else 1
    for _ in range(clicks):
        user32.mouse_event(down, 0, 0, 0, 0)
        time.sleep(0.02)
        user32.mouse_event(up, 0, 0, 0, 0)
        if clicks == 2:
            time.sleep(0.06)

    pos = f" at ({x}, {y})" if (x is not None and y is not None) else ""
    kind = "Double-clicked" if double else "Clicked"
    return f"{kind} {b} mouse button{pos}."


def window_action(action: str) -> str:
    act = (action or "").strip().lower().replace("-", "_").replace(" ", "_")
    mapping = {
        "switch": ("alt+tab", "Switched window."),
        "switch_window": ("alt+tab", "Switched window."),
        "next_window": ("alt+tab", "Switched window."),
        "snap_left": ("win+left", "Snapped active window left."),
        "snap_right": ("win+right", "Snapped active window right."),
        "maximize": ("win+up", "Maximized active window."),
        "minimize": ("win+down", "Minimized active window."),
        "new_tab": ("ctrl+t", "Opened a new tab."),
        "close_tab": ("ctrl+w", "Closed the current tab."),
        "next_tab": ("ctrl+tab", "Switched to next tab."),
        "prev_tab": ("ctrl+shift+tab", "Switched to previous tab."),
        "refresh": ("ctrl+r", "Refreshed."),
        "reload": ("ctrl+r", "Refreshed."),
        "zoom_in": ("ctrl+plus", "Zoomed in."),
        "zoom_out": ("ctrl+minus", "Zoomed out."),
        "copy": ("ctrl+c", "Copied selection."),
        "paste": ("ctrl+v", "Pasted."),
        "undo": ("ctrl+z", "Undid last action."),
        "select_all": ("ctrl+a", "Selected all."),
    }
    if act not in mapping:
        return f"Unknown window action '{action}'."
    hotkey, msg = mapping[act]
    press_hotkey(hotkey)
    return msg
