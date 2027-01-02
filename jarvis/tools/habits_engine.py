from __future__ import annotations

import json
from datetime import datetime
from typing import Dict, List, Optional

from jarvis.config import DATA_DIR

HABITS_PATH = DATA_DIR / "habit_patterns.json"


class HabitEngine:
    """100% local pattern learner that spots recurring app-by-hour habits and offers subtle suggestions."""

    def __init__(self) -> None:
        self._data: Dict[str, Dict[str, int]] = self._load()

    def _load(self) -> Dict[str, Dict[str, int]]:
        try:
            if HABITS_PATH.exists():
                raw = json.loads(HABITS_PATH.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    return raw
        except Exception:
            pass
        return {}

    def _save(self) -> None:
        try:
            DATA_DIR.mkdir(parents=True, exist_ok=True)
            HABITS_PATH.write_text(json.dumps(self._data, indent=2), encoding="utf-8")
        except Exception:
            pass

    def record_app(self, app_name: str, hour: Optional[int] = None) -> None:
        app = (app_name or "").strip().lower().removesuffix(".exe")
        if not app:
            return
        hr = str(datetime.now().hour if hour is None else int(hour) % 24)
        bucket = self._data.setdefault(hr, {})
        bucket[app] = int(bucket.get(app, 0)) + 1
        self._save()

    def suggest(self, hour: Optional[int] = None, min_hits: int = 3) -> str:
        hr_int = datetime.now().hour if hour is None else int(hour) % 24
        bucket = self._data.get(str(hr_int)) or {}
        if not bucket:
            return "Still learning your habits, sir. Check back after a bit more usage."
        top: List[tuple[str, int]] = sorted(bucket.items(), key=lambda x: x[1], reverse=True)
        strong = [name for name, cnt in top[:3] if cnt >= min_hits]
        if not strong:
            return "No strong habit patterns for this hour yet."
        period = datetime.now().replace(hour=hr_int, minute=0).strftime("%I %p").lstrip("0")
        apps_txt = ", ".join(s.title() for s in strong)
        return f"Around {period} you usually use {apps_txt}. Want me to launch them or engage a shield?"
