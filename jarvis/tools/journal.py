from __future__ import annotations

import json
import time
from datetime import datetime, timedelta
from typing import Dict, List

from jarvis.config import DATA_DIR

JOURNAL_PATH = DATA_DIR / "journal.json"


def _load() -> Dict[str, List[Dict[str, object]]]:
    try:
        if JOURNAL_PATH.exists():
            data = json.loads(JOURNAL_PATH.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return {
                    "expenses": list(data.get("expenses") or []),
                    "habits": list(data.get("habits") or []),
                }
    except Exception:
        pass
    return {"expenses": [], "habits": []}


def _save(data: Dict[str, List[Dict[str, object]]]) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    JOURNAL_PATH.write_text(json.dumps(data, indent=2), encoding="utf-8")


def log_expense(amount: float, category: str = "general", note: str = "") -> str:
    try:
        amt = float(amount)
    except Exception:
        return "Provide a valid expense amount."
    if amt <= 0:
        return "Amount must be greater than zero."
    cat = (category or "general").strip().lower()
    data = _load()
    data["expenses"].append(
        {
            "ts": time.time(),
            "date": datetime.now().strftime("%Y-%m-%d"),
            "amount": round(amt, 2),
            "category": cat,
            "note": (note or "").strip(),
        }
    )
    _save(data)
    label = f" for {note}" if note.strip() else f" ({cat})"
    return f"Logged {amt:,.2f}{label}."


def expense_summary(days: int = 7) -> str:
    cutoff = time.time() - max(1, int(days)) * 86400
    data = _load()
    recent = [e for e in data["expenses"] if float(e.get("ts", 0)) >= cutoff]
    if not recent:
        return f"No expenses logged in the last {days} day(s)."
    total = sum(float(e.get("amount", 0)) for e in recent)
    by_cat: Dict[str, float] = {}
    for e in recent:
        c = str(e.get("category") or "general")
        by_cat[c] = by_cat.get(c, 0.0) + float(e.get("amount", 0))
    top = ", ".join(f"{k}: {v:,.0f}" for k, v in sorted(by_cat.items(), key=lambda x: x[1], reverse=True)[:4])
    return f"Last {days} days total: {total:,.2f} ({top})."


def log_habit(name: str) -> str:
    clean = (name or "").strip().lower()
    if not clean:
        return "Tell me which habit to log."
    data = _load()
    today = datetime.now().strftime("%Y-%m-%d")
    data["habits"].append({"ts": time.time(), "date": today, "name": clean})
    _save(data)
    return f"Marked '{clean}' done for today, sir."


def habit_summary(days: int = 7) -> str:
    cutoff_date = (datetime.now() - timedelta(days=max(1, int(days)) - 1)).strftime("%Y-%m-%d")
    data = _load()
    counts: Dict[str, int] = {}
    for h in data["habits"]:
        if str(h.get("date", "")) >= cutoff_date:
            n = str(h.get("name") or "")
            if n:
                counts[n] = counts.get(n, 0) + 1
    if not counts:
        return f"No habits logged in the last {days} day(s)."
    parts = [f"{k}: {v}x" for k, v in sorted(counts.items(), key=lambda x: x[1], reverse=True)[:5]]
    return f"Habits (last {days}d): " + ", ".join(parts) + "."
