from __future__ import annotations

import ast
import json
import operator
import urllib.parse
import uuid
from datetime import datetime
from typing import Callable, Dict, List

import requests

from jarvis.config import DATA_DIR

MEMORIES_PATH = DATA_DIR / "memories.json"

_OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Pow: operator.pow,
    ast.Mod: operator.mod,
    ast.USub: operator.neg,
    ast.UAdd: operator.pos,
}


def _safe_eval(node):
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return float(node.value)
    if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
        left = _safe_eval(node.left)
        right = _safe_eval(node.right)
        if isinstance(node.op, ast.Pow) and abs(right) > 100:
            raise ValueError("Exponent too large")
        return _OPS[type(node.op)](left, right)
    if isinstance(node, ast.UnaryOp) and type(node.op) in _OPS:
        return _OPS[type(node.op)](_safe_eval(node.operand))
    raise ValueError("Unsupported expression")


def calculate(expression: str) -> str:
    expr = (expression or "").strip().replace("×", "*").replace("÷", "/").replace("^", "**")
    if not expr:
        return "Give me an expression to calculate, sir."
    try:
        tree = ast.parse(expr, mode="eval")
        val = _safe_eval(tree.body)
        if abs(val - round(val)) < 1e-9:
            return f"That's {int(round(val))}."
        return f"That's {val:.4g}."
    except Exception:
        return "I couldn't calculate that cleanly."


def get_weather(city: str = "") -> str:
    loc = urllib.parse.quote((city or "").strip())
    url = f"https://wttr.in/{loc}?format=j1" if loc else "https://wttr.in/?format=j1"
    try:
        resp = requests.get(url, headers={"User-Agent": "NOVA/1.0"}, timeout=7.0)
        resp.raise_for_status()
        data = resp.json()
        cur = (data.get("current_condition") or [{}])[0]
        area = (data.get("nearest_area") or [{}])[0]
        place = (
            ((area.get("areaName") or [{}])[0]).get("value")
            or city
            or "your area"
        )
        temp_c = cur.get("temp_C", "?")
        feels = cur.get("FeelsLikeC", temp_c)
        desc = (((cur.get("weatherDesc") or [{}])[0]).get("value") or "clear").lower()
        return f"It's {temp_c} degrees and {desc} in {place}, feels like {feels}."
    except Exception as exc:
        return f"Couldn't fetch the weather right now ({exc})."


def quick_answer(topic: str) -> str:
    q = (topic or "").strip()
    if not q:
        return "What would you like me to look up, sir?"
    try:
        slug = urllib.parse.quote(q.replace(" ", "_"))
        url = f"https://en.wikipedia.org/api/rest_v1/page/summary/{slug}"
        resp = requests.get(url, headers={"User-Agent": "NOVA-Assistant/1.0"}, timeout=6.0)
        if resp.status_code == 200:
            extract = str(resp.json().get("extract") or "").strip()
            if extract:
                first_sentence = extract.split(". ")[0].strip().rstrip(".")
                return f"{first_sentence}."
        return f"I couldn't find a quick summary for '{q}'."
    except Exception:
        return "Couldn't reach the knowledge base right now."


class MemoryManager:
    """Persistent personal facts & preferences injected automatically into NOVA's context."""

    def __init__(self) -> None:
        self._items: List[Dict[str, str]] = self._load()

    def _load(self) -> List[Dict[str, str]]:
        try:
            if MEMORIES_PATH.exists():
                raw = json.loads(MEMORIES_PATH.read_text(encoding="utf-8"))
                if isinstance(raw, list):
                    return [x for x in raw if isinstance(x, dict) and x.get("fact")]
        except Exception:
            pass
        return []

    def _save(self) -> None:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        MEMORIES_PATH.write_text(json.dumps(self._items, indent=2), encoding="utf-8")

    def prompt_block(self) -> str:
        if not self._items:
            return ""
        lines = [f"- {it['fact']}" for it in self._items[-20:]]
        return "Things you remember about the user:\n" + "\n".join(lines) + "\n"

    def remember(self, fact: str) -> str:
        clean = (fact or "").strip().rstrip(".")
        if not clean:
            return "Tell me what you'd like me to remember, sir."
        if any(it["fact"].lower() == clean.lower() for it in self._items):
            return "Already noted, sir."
        self._items.append(
            {
                "id": uuid.uuid4().hex[:6],
                "fact": clean,
                "saved_at": datetime.now().strftime("%Y-%m-%d"),
            }
        )
        self._save()
        return f"Noted—I'll remember that {clean}."

    def recall(self, query: str = "") -> str:
        if not self._items:
            return "I don't have any saved memories yet, sir."
        q = (query or "").strip().lower()
        hits = [it["fact"] for it in self._items if not q or q in it["fact"].lower()]
        if not hits:
            return f"I don't remember anything about '{query}'."
        return "I remember: " + "; ".join(hits[-6:]) + "."

    def forget(self, query: str) -> str:
        q = (query or "").strip().lower()
        if not q:
            return "Tell me which memory to forget."
        if q == "all":
            count = len(self._items)
            self._items.clear()
            self._save()
            return f"Cleared all {count} memories."
        kept = [it for it in self._items if q != it["id"].lower() and q not in it["fact"].lower()]
        removed = len(self._items) - len(kept)
        if not removed:
            return f"No memory matched '{query}'."
        self._items = kept
        self._save()
        return f"Forgotten {removed} item(s)."


def morning_briefing(
    get_status_fn: Callable[[], dict],
    timers_summary: str,
    city: str = "",
) -> str:
    now = datetime.now()
    hour = now.hour
    greet = "Good morning" if hour < 12 else ("Good afternoon" if hour < 17 else "Good evening")
    time_str = now.strftime("%I:%M %p").lstrip("0")
    day_str = now.strftime("%A, %B %d")

    parts = [f"{greet}, sir. It's {time_str} on {day_str}."]
    weather = get_weather(city)
    if weather.startswith("It's "):
        parts.append(weather)

    try:
        st = get_status_fn()
        cpu = round(float(st.get("cpu_percent") or 0))
        ram = round(float(st.get("ram_percent") or 0))
        disk = round(float(st.get("disk_free_gb") or 0))
        parts.append(f"Systems are nominal—CPU at {cpu}%, RAM at {ram}%, with {disk} gigs free.")
    except Exception:
        pass

    if "no active timers" not in timers_summary.lower():
        parts.append(timers_summary)
    return " ".join(parts)
