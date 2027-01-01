from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from typing import Dict, List

from jarvis.config import DATA_DIR

PLUGINS_DIR = DATA_DIR / "plugins"

_EXAMPLE_README = """N.O.V.A. Drop-In Plugin Folder
==============================
Place any .py file in this folder (files starting with '_' are ignored).
N.O.V.A. loads them automatically on startup or when you say "reload plugins".

Option 1 — Export a TOOLS list:
    TOOLS = [
        {
            "name": "coin_flip",
            "description": "Flip a coin and return heads or tails.",
            "parameters": {"type": "object", "properties": {}},
            "handler": lambda: __import__("random").choice(["Heads, sir.", "Tails, sir."]),
        }
    ]

Option 2 — Implement register(registry):
    from jarvis.tools.registry import ToolDefinition

    def register(registry):
        registry.register(
            ToolDefinition(
                name="hello_plugin",
                description="Say hello from a custom plugin.",
                parameters={"type": "object", "properties": {}},
                handler=lambda: "Hello from your custom plugin, sir.",
            )
        )
"""


def ensure_plugins_dir() -> Path:
    PLUGINS_DIR.mkdir(parents=True, exist_ok=True)
    readme = PLUGINS_DIR / "README.txt"
    if not readme.exists():
        try:
            readme.write_text(_EXAMPLE_README, encoding="utf-8")
        except Exception:
            pass
    return PLUGINS_DIR


class PluginManager:
    """Safely loads user-created drop-in Python tool plugins from %LOCALAPPDATA%\\Jarvis\\plugins\\."""

    def __init__(self) -> None:
        self.loaded: List[str] = []
        self.errors: Dict[str, str] = {}

    def load_into(self, registry) -> int:
        from jarvis.tools.registry import ToolDefinition

        folder = ensure_plugins_dir()
        self.loaded.clear()
        self.errors.clear()
        count = 0

        for py_file in sorted(folder.glob("*.py")):
            if py_file.name.startswith("_"):
                continue
            mod_name = f"nova_plugin_{py_file.stem}"
            try:
                spec = importlib.util.spec_from_file_location(mod_name, str(py_file))
                if spec is None or spec.loader is None:
                    self.errors[py_file.name] = "Could not load module spec."
                    continue
                module = importlib.util.module_from_spec(spec)
                sys.modules[mod_name] = module
                spec.loader.exec_module(module)

                reg_fn = getattr(module, "register", None)
                if callable(reg_fn):
                    reg_fn(registry)
                    self.loaded.append(py_file.name)
                    count += 1
                    continue

                tools = getattr(module, "TOOLS", None)
                if isinstance(tools, list):
                    registered_here = 0
                    for entry in tools:
                        if not isinstance(entry, dict) or not entry.get("name") or not callable(entry.get("handler")):
                            continue
                        registry.register(
                            ToolDefinition(
                                name=str(entry["name"]),
                                description=str(entry.get("description") or "Custom plugin tool."),
                                parameters=entry.get("parameters") or {"type": "object", "properties": {}},
                                handler=entry["handler"],
                            )
                        )
                        registered_here += 1
                    if registered_here:
                        self.loaded.append(f"{py_file.name} ({registered_here} tool(s))")
                        count += 1
            except Exception as exc:
                self.errors[py_file.name] = str(exc)
        return count

    def summary(self) -> str:
        if not self.loaded and not self.errors:
            return f"No custom plugins loaded yet. Drop .py files into {PLUGINS_DIR}."
        parts = []
        if self.loaded:
            parts.append("Loaded: " + ", ".join(self.loaded))
        if self.errors:
            parts.append("Errors: " + ", ".join(f"{k} ({v})" for k, v in self.errors.items()))
        return " | ".join(parts)
