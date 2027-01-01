from __future__ import annotations

import ctypes
import json
import time
from typing import Dict

from jarvis.config import DATA_DIR
from jarvis.tools.clipboard import write_clipboard

SNIPPETS_PATH = DATA_DIR / "snippets.json"
KEYEVENTF_KEYUP = 0x0002


def _load() -> Dict[str, str]:
    try:
        if SNIPPETS_PATH.exists():
            data = json.loads(SNIPPETS_PATH.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return {str(k).lower(): str(v) for k, v in data.items()}
    except Exception:
        pass
    return {}


def _save(items: Dict[str, str]) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    SNIPPETS_PATH.write_text(json.dumps(items, indent=2), encoding="utf-8")


def save_snippet(name: str, text: str) -> str:
    key = (name or "").strip().lower()
    body = str(text or "")
    if not key or not body:
        return "Provide both a snippet name and text."
    items = _load()
    items[key] = body
    _save(items)
    return f"Saved snippet '{key}'."


def list_snippets() -> str:
    items = _load()
    if not items:
        return "No saved text snippets yet."
    return "Snippets: " + ", ".join(sorted(items.keys())) + "."


def delete_snippet(name: str) -> str:
    key = (name or "").strip().lower()
    items = _load()
    if key not in items:
        return f"No snippet named '{name}'."
    items.pop(key)
    _save(items)
    return f"Deleted snippet '{key}'."


def paste_snippet(name: str, paste_now: bool = True) -> str:
    key = (name or "").strip().lower()
    items = _load()
    text = items.get(key)
    if text is None:
        for k, v in items.items():
            if key and key in k:
                key, text = k, v
                break
    if text is None:
        return f"Couldn't find snippet '{name}'."
    write_clipboard(text)
    if paste_now:
        try:
            time.sleep(0.12)
            u32 = ctypes.windll.user32
            u32.keybd_event(0x11, 0, 0, 0)
            u32.keybd_event(0x56, 0, 0, 0)
            time.sleep(0.02)
            u32.keybd_event(0x56, 0, KEYEVENTF_KEYUP, 0)
            u32.keybd_event(0x11, 0, KEYEVENTF_KEYUP, 0)
            return f"Pasted snippet '{key}'."
        except Exception:
            pass
    return f"Copied snippet '{key}' to clipboard."
