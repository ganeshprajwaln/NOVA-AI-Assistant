from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from typing import Callable, List


@dataclass
class UndoEntry:
    description: str
    undo_fn: Callable[[], str]
    created_at: float


class UndoManager:
    """Thread-safe LIFO undo stack for reversible N.O.V.A. actions."""

    def __init__(self, max_items: int = 25) -> None:
        self._lock = threading.Lock()
        self._stack: List[UndoEntry] = []
        self._max_items = max(5, int(max_items))

    def record(self, description: str, undo_fn: Callable[[], str]) -> None:
        entry = UndoEntry(description=str(description), undo_fn=undo_fn, created_at=time.time())
        with self._lock:
            self._stack.append(entry)
            if len(self._stack) > self._max_items:
                self._stack = self._stack[-self._max_items :]

    def undo_last(self) -> str:
        with self._lock:
            if not self._stack:
                return "Nothing to undo, sir."
            entry = self._stack.pop()
        try:
            res = entry.undo_fn()
            return f"Undid '{entry.description}'. {res}".strip()
        except Exception as exc:
            return f"Couldn't undo '{entry.description}': {exc}"

    def list_history(self, limit: int = 6) -> str:
        with self._lock:
            if not self._stack:
                return "Undo stack is empty."
            recent = list(reversed(self._stack[-max(1, int(limit)):]))
        return "Undoable: " + "; ".join(e.description for e in recent) + "."

    def clear(self) -> None:
        with self._lock:
            self._stack.clear()


GLOBAL_UNDO = UndoManager()


def record_undo(description: str, undo_fn: Callable[[], str]) -> None:
    GLOBAL_UNDO.record(description, undo_fn)
