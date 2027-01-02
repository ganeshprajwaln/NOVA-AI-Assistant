from __future__ import annotations

import json
from typing import Dict, List

from jarvis.config import DATA_DIR

LAYOUTS_PATH = DATA_DIR / "window_layouts.json"


def _load() -> Dict[str, List[Dict[str, object]]]:
    try:
        if LAYOUTS_PATH.exists():
            data = json.loads(LAYOUTS_PATH.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
    except Exception:
        pass
    return {}


def _save(data: Dict[str, List[Dict[str, object]]]) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    LAYOUTS_PATH.write_text(json.dumps(data, indent=2), encoding="utf-8")


def _enum_user_windows() -> List[Dict[str, object]]:
    import psutil
    import win32gui
    import win32process

    rows: List[Dict[str, object]] = []

    def _cb(hwnd, _):
        if not win32gui.IsWindowVisible(hwnd):
            return
        title = (win32gui.GetWindowText(hwnd) or "").strip()
        if not title or title.lower().startswith("n.o.v.a."):
            return
        rect = win32gui.GetWindowRect(hwnd)
        w, h = rect[2] - rect[0], rect[3] - rect[1]
        if w < 160 or h < 120:
            return
        try:
            _, pid = win32process.GetWindowThreadProcessId(hwnd)
            proc = (psutil.Process(pid).name() or "").lower()
        except Exception:
            proc = ""
        if proc in {"textinputhost.exe", "applicationframehost.exe", "shellexperiencehost.exe"}:
            return
        rows.append(
            {
                "process": proc,
                "title": title[:60],
                "x": int(rect[0]),
                "y": int(rect[1]),
                "w": int(w),
                "h": int(h),
            }
        )

    win32gui.EnumWindows(_cb, None)
    return rows


def save_layout(name: str) -> str:
    key = (name or "").strip().lower()
    if not key:
        return "Give this window layout a name."
    try:
        wins = _enum_user_windows()
    except Exception as exc:
        return f"Couldn't inspect windows: {exc}"
    if not wins:
        return "No resizable desktop windows found to save."
    data = _load()
    data[key] = wins
    _save(data)
    return f"Saved layout '{key}' with {len(wins)} window(s), sir."


def list_layouts() -> str:
    data = _load()
    if not data:
        return "No saved window layouts yet."
    return "Layouts: " + ", ".join(f"{k} ({len(v)} wins)" for k, v in sorted(data.items())) + "."


def delete_layout(name: str) -> str:
    key = (name or "").strip().lower()
    data = _load()
    if key not in data:
        return f"No layout named '{name}'."
    data.pop(key)
    _save(data)
    return f"Deleted layout '{key}'."


def load_layout(name: str) -> str:
    key = (name or "").strip().lower()
    data = _load()
    entries = data.get(key)
    if not entries:
        return f"Couldn't find layout '{name}'."
    try:
        import psutil
        import win32con
        import win32gui
        import win32process

        live: List[tuple[int, str, str]] = []

        def _cb(hwnd, _):
            if not win32gui.IsWindowVisible(hwnd):
                return
            t = (win32gui.GetWindowText(hwnd) or "").strip()
            if not t:
                return
            try:
                _, pid = win32process.GetWindowThreadProcessId(hwnd)
                proc = (psutil.Process(pid).name() or "").lower()
            except Exception:
                proc = ""
            live.append((hwnd, proc, t.lower()))

        win32gui.EnumWindows(_cb, None)
        used = set()
        moved = 0
        for item in entries:
            proc_q = str(item.get("process") or "").lower()
            title_q = str(item.get("title") or "").lower()[:18]
            match = None
            for hwnd, proc, tlow in live:
                if hwnd in used:
                    continue
                if proc_q and proc == proc_q and (not title_q or title_q in tlow):
                    match = hwnd
                    break
            if match is None and proc_q:
                for hwnd, proc, _ in live:
                    if hwnd not in used and proc == proc_q:
                        match = hwnd
                        break
            if match is not None:
                used.add(match)
                try:
                    win32gui.ShowWindow(match, win32con.SW_RESTORE)
                    win32gui.MoveWindow(match, int(item["x"]), int(item["y"]), int(item["w"]), int(item["h"]), True)
                    moved += 1
                except Exception:
                    continue
        if moved == 0:
            return f"None of the apps in layout '{key}' are currently open."
        return f"Restored layout '{key}' ({moved} window(s) snapped into place)."
    except Exception as exc:
        return f"Couldn't restore layout: {exc}"
