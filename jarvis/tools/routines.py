from __future__ import annotations

import json
from typing import Callable, Dict, List

from jarvis.config import DATA_DIR

ROUTINES_PATH = DATA_DIR / "routines.json"


def default_routines() -> Dict[str, List[str]]:
    return {
        "gaming mode": ["set volume to 60%", "open steam", "open discord"],
        "work mode": ["set volume to 35%", "open vs code", "open downloads"],
        "study mode": ["set volume to 25%", "play lofi hip hop on youtube", "open notepad"],
        "chill mode": ["set volume to 40%", "open youtube"],
    }


class RoutineManager:
    """Persistent user-defined multi-step command routines (e.g. 'gaming mode')."""

    def __init__(self) -> None:
        self._routines: Dict[str, List[str]] = self._load()

    def _load(self) -> Dict[str, List[str]]:
        if ROUTINES_PATH.exists():
            try:
                raw = json.loads(ROUTINES_PATH.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    return {str(k).lower().strip(): [str(c) for c in v] for k, v in raw.items() if isinstance(v, list)}
            except Exception:
                pass
        data = default_routines()
        self._save(data)
        return data

    def _save(self, data: Dict[str, List[str]]) -> None:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        ROUTINES_PATH.write_text(json.dumps(data, indent=2), encoding="utf-8")

    def names(self) -> List[str]:
        return list(self._routines.keys())

    def has_routine(self, name: str) -> bool:
        return (name or "").strip().lower() in self._routines

    def list_routines(self) -> str:
        if not self._routines:
            return "No routines saved yet."
        return "Routines: " + ", ".join(name.title() for name in self._routines.keys()) + "."

    def create_routine(self, name: str, commands: List[str]) -> str:
        key = (name or "").strip().lower()
        steps = [str(c).strip() for c in commands if str(c).strip()]
        if not key or not steps:
            return "Please provide a routine name and at least one command."
        self._routines[key] = steps
        self._save(self._routines)
        return f"Saved routine '{key.title()}' with {len(steps)} steps."

    def delete_routine(self, name: str) -> str:
        key = (name or "").strip().lower()
        if key not in self._routines:
            return f"No routine named '{name}'."
        del self._routines[key]
        self._save(self._routines)
        return f"Deleted routine '{key.title()}'."

    def run_routine(self, name: str, executor: Callable[[str], str]) -> str:
        import time

        key = (name or "").strip().lower()
        steps = self._routines.get(key)
        if not steps:
            return f"No routine named '{name}'."
        issues: List[str] = []
        for idx, step in enumerate(steps):
            try:
                res = str(executor(step) or "")
                low = res.lower()
                if any(bad in low for bad in ("skipped unknown", "couldn't find", "didn't open", "failed")):
                    issues.append(res)
            except Exception as exc:
                issues.append(str(exc))
            if idx < len(steps) - 1:
                time.sleep(0.35)
        if issues:
            return f"{key.title()} ran with an issue: {issues[0]}"
        return f"{key.title()} activated, sir."
