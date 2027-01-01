from __future__ import annotations

import difflib
import os
import shutil
import subprocess
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import psutil

from jarvis.config import JarvisConfig

PROTECTED_PROCESSES = {
    "system",
    "system idle process",
    "registry",
    "smss.exe",
    "csrss.exe",
    "wininit.exe",
    "services.exe",
    "lsass.exe",
    "svchost.exe",
    "winlogon.exe",
    "dwm.exe",
    "explorer.exe",
    "taskmgr.exe",
    "fontdrvhost.exe",
    "sihost.exe",
    "conhost.exe",
    "searchhost.exe",
    "startmenuexperiencehost.exe",
    "shellexperiencehost.exe",
    "python.exe",
    "pythonw.exe",
    "ollama.exe",
}


class AppIndex:
    """Indexes Windows Start Menu shortcuts so natural app names launch reliably."""

    def __init__(self) -> None:
        self._shortcuts: Dict[str, Path] = {}
        self.refresh()

    def refresh(self) -> None:
        shortcuts: Dict[str, Path] = {}
        roots = [
            Path(os.environ.get("APPDATA", "")) / "Microsoft" / "Windows" / "Start Menu" / "Programs",
            Path(os.environ.get("PROGRAMDATA", "")) / "Microsoft" / "Windows" / "Start Menu" / "Programs",
        ]
        for root in roots:
            if not root.exists():
                continue
            for path in root.rglob("*.lnk"):
                key = path.stem.strip().lower()
                if any(bad in key for bad in ("uninstall", "readme", "help", "documentation")):
                    continue
                shortcuts.setdefault(key, path)
        self._shortcuts = shortcuts

    def find_shortcut(self, query: str) -> Optional[Tuple[str, Path]]:
        q = query.strip().lower()
        if q in self._shortcuts:
            return q, self._shortcuts[q]

        # Substring match (prefer shortest matching name)
        substr = [(k, v) for k, v in self._shortcuts.items() if q in k]
        if substr:
            substr.sort(key=lambda item: len(item[0]))
            return substr[0]

        # Fuzzy match
        matches = difflib.get_close_matches(q, list(self._shortcuts.keys()), n=1, cutoff=0.62)
        if matches:
            return matches[0], self._shortcuts[matches[0]]
        return None


_APP_INDEX: Optional[AppIndex] = None


def get_app_index() -> AppIndex:
    global _APP_INDEX
    if _APP_INDEX is None:
        _APP_INDEX = AppIndex()
    return _APP_INDEX


def _launch_target(target: str) -> None:
    if target.endswith(":") or "://" in target or target.startswith("ms-"):
        os.startfile(target)  # type: ignore[attr-defined]
        return

    path = Path(target)
    if path.exists():
        os.startfile(str(path))  # type: ignore[attr-defined]
        return

    resolved = shutil.which(target)
    if resolved:
        subprocess.Popen(
            [resolved],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP,
        )
        return

    # Fallback: let Windows shell resolve App Paths (e.g. winword.exe, chrome.exe, msedge.exe)
    os.startfile(target)  # type: ignore[attr-defined]


def open_app(app_name: str, config: JarvisConfig) -> str:
    raw = app_name.strip()
    if not raw:
        return "Please tell me which application you want to open."

    key = raw.lower()
    compact = key.replace(" ", "")
    # 1. Exact alias match (including space-stripped like "note pad" -> "notepad")
    aliases = {k.lower(): v for k, v in config.app_aliases.items()}
    compact_aliases = {k.replace(" ", ""): v for k, v in aliases.items()}
    matched_alias_target = aliases.get(key) or compact_aliases.get(compact)
    if matched_alias_target:
        target = matched_alias_target
        try:
            _launch_target(target)
            return f"Opened {raw}."
        except Exception as exc:
            # If alias fails (e.g., spotify: URI not installed), keep searching shortcuts
            last_err = str(exc)
    else:
        last_err = ""

    # 2. Start Menu shortcut index
    found = get_app_index().find_shortcut(key)
    if found:
        name, lnk = found
        try:
            os.startfile(str(lnk))  # type: ignore[attr-defined]
            return f"Opened {lnk.stem}."
        except Exception as exc:
            last_err = str(exc)

    # 3. Direct executable / PATH fallback
    for candidate in (key, f"{key}.exe"):
        resolved = shutil.which(candidate)
        if resolved:
            try:
                _launch_target(resolved)
                return f"Opened {raw}."
            except Exception as exc:
                last_err = str(exc)

    # 4. Try fuzzy alias match
    alias_match = difflib.get_close_matches(key, list(aliases.keys()), n=1, cutoff=0.72)
    if alias_match:
        target = aliases[alias_match[0]]
        try:
            _launch_target(target)
            return f"Opened {alias_match[0]}."
        except Exception as exc:
            last_err = str(exc)

    # Refresh index once in case a new app was installed
    get_app_index().refresh()
    found = get_app_index().find_shortcut(key)
    if found:
        _, lnk = found
        try:
            os.startfile(str(lnk))  # type: ignore[attr-defined]
            return f"Opened {lnk.stem}."
        except Exception as exc:
            last_err = str(exc)

    detail = f" ({last_err})" if last_err else ""
    return f"I couldn't find or open '{raw}'{detail}."


def close_app(app_name: str, config: JarvisConfig) -> str:
    raw = app_name.strip()
    if not raw:
        return "Please specify which app to close."

    key = raw.lower()
    compact_key = key.replace(" ", "")
    aliases = {k.lower(): v for k, v in config.app_aliases.items()}
    compact_aliases = {k.replace(" ", ""): v for k, v in aliases.items()}
    targets = {key, compact_key, f"{key}.exe", f"{compact_key}.exe"}
    alias_entry = aliases.get(key) or compact_aliases.get(compact_key)
    if alias_entry:
        alias_val = Path(alias_entry).name.lower()
        if alias_val and ":" not in alias_val:
            targets.add(alias_val)
            targets.add(alias_val.removesuffix(".exe"))

    matched: List[psutil.Process] = []
    for proc in psutil.process_iter(["pid", "name"]):
        try:
            pname = (proc.info["name"] or "").lower()
            if not pname or pname in PROTECTED_PROCESSES:
                continue
            stem = pname.removesuffix(".exe")
            if pname in targets or stem in targets or any(t and len(t) >= 3 and t in stem for t in targets):
                matched.append(proc)
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue

    if not matched:
        return f"No running user application matched '{raw}'."

    closed_names = set()
    for proc in matched:
        try:
            name = proc.name()
            proc.terminate()
            closed_names.add(name)
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue

    if not closed_names:
        return f"I found '{raw}', but Windows denied permission to close it."

    _, alive = psutil.wait_procs(matched, timeout=2.0)
    for proc in alive:
        try:
            proc.kill()
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            pass

    return f"Closed {', '.join(sorted(closed_names))}."


def list_running_apps() -> str:
    apps = set()
    try:
        import win32gui
        import win32process

        def _enum_cb(hwnd: int, _: object) -> None:
            if not win32gui.IsWindowVisible(hwnd):
                return
            title = win32gui.GetWindowText(hwnd).strip()
            if not title:
                return
            _, pid = win32process.GetWindowThreadProcessId(hwnd)
            try:
                pname = psutil.Process(pid).name()
                if pname.lower() in {"textinputhost.exe", "applicationframehost.exe"}:
                    return
                apps.add(f"{pname.removesuffix('.exe')} ({title[:48]})")
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                pass

        win32gui.EnumWindows(_enum_cb, None)
    except Exception:
        for proc in psutil.process_iter(["name", "memory_info"]):
            try:
                pname = proc.info["name"] or ""
                if pname.lower() not in PROTECTED_PROCESSES and proc.info["memory_info"].rss > 40 * 1024 * 1024:
                    apps.add(pname.removesuffix(".exe"))
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue

    if not apps:
        return "No visible applications found."
    ordered = sorted(apps)[:20]
    return "Running apps: " + ", ".join(ordered)
