from __future__ import annotations

from typing import List

from jarvis.tools.routines import RoutineManager


class RoutineTeacher:
    """Captures spoken/typed commands into a replayable named routine ('teach me' mode)."""

    def __init__(self, routines: RoutineManager) -> None:
        self.routines = routines
        self._active = False
        self._name = ""
        self._steps: List[str] = []

    @property
    def is_teaching(self) -> bool:
        return self._active

    def start(self, name: str) -> str:
        clean = (name or "").strip().lower()
        if not clean:
            return "Tell me what to name this routine first."
        self._active = True
        self._name = clean
        self._steps = []
        return f"Teaching mode active for '{clean}'. Tell me each step, then say 'finish teaching'."

    def add_step(self, step: str) -> str:
        if not self._active:
            return "Not currently teaching a routine."
        clean = (step or "").strip()
        if not clean:
            return "Empty step ignored."
        self._steps.append(clean)
        return f"Recorded step {len(self._steps)}: {clean}"

    def finish(self) -> str:
        if not self._active:
            return "No routine is currently being taught."
        name = self._name
        steps = list(self._steps)
        self._active = False
        self._name = ""
        self._steps = []
        if not steps:
            return f"Cancelled teaching '{name}' because no steps were recorded."
        self.routines.create_routine(name, steps)
        return f"Saved routine '{name}' with {len(steps)} step(s), sir."

    def cancel(self) -> str:
        if not self._active:
            return "No teaching session is active."
        name = self._name
        self._active = False
        self._name = ""
        self._steps = []
        return f"Cancelled teaching '{name}'."
