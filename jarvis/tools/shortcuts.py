from __future__ import annotations

import json
import os
import webbrowser
from typing import Dict

from jarvis.config import DATA_DIR

SHORTCUTS_PATH = DATA_DIR / "discord_shortcuts.json"


class ShortcutManager:
    """Instant deep-link shortcuts (discord://, apps, URLs, files) shared with discord_join."""

    def __init__(self) -> None:
        self._items: Dict[str, str] = self._load()

    def _load(self) -> Dict[str, str]:
        try:
            if SHORTCUTS_PATH.exists():
                raw = json.loads(SHORTCUTS_PATH.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    return {str(k).lower().strip(): str(v).strip() for k, v in raw.items() if str(k).strip()}
        except Exception:
            pass
        return {}

    def _save(self) -> None:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        SHORTCUTS_PATH.write_text(json.dumps(self._items, indent=2), encoding="utf-8")

    def items(self) -> Dict[str, str]:
        self._items = self._load()
        return dict(self._items)

    def save(self, name: str, target: str) -> str:
        key = (name or "").strip().lower()
        val = (target or "").strip()
        if not key or not val:
            return "Provide both a shortcut name and a URL, discord:// link, or path."
        self._items = self._load()
        self._items[key] = val
        self._save()
        return f"Saved shortcut '{name}'."

    def delete(self, name: str) -> str:
        key = (name or "").strip().lower()
        self._items = self._load()
        if key not in self._items:
            return f"No shortcut named '{name}'."
        del self._items[key]
        self._save()
        return f"Deleted shortcut '{name}'."

    def list_shortcuts(self) -> str:
        data = self.items()
        if not data:
            return "No deep-link shortcuts saved yet, sir."
        return "Shortcuts: " + ", ".join(sorted(data.keys())) + "."

    def open_shortcut(self, name: str) -> str:
        key = (name or "").strip().lower()
        data = self.items()
        target = data.get(key)
        if not target:
            for k, v in data.items():
                if key and (key in k or k in key):
                    target = v
                    break
        if not target:
            return f"No shortcut matching '{name}'."
        try:
            if target.startswith(("http://", "https://")):
                webbrowser.open(target)
            else:
                os.startfile(target)  # type: ignore[attr-defined]
            return f"Opening '{name}', sir."
        except Exception as exc:
            return f"Couldn't open shortcut '{name}': {exc}"
