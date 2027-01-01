from __future__ import annotations

import os
import urllib.parse
import webbrowser
from pathlib import Path
from typing import Dict, List, Optional

from jarvis.config import SCREENSHOT_DIR, JarvisConfig


def _win_known_folder(guid_str: str, fallback: Path) -> Path:
    """Resolve real Windows shell folder (handles OneDrive-redirected Desktop/Documents/Pictures)."""
    try:
        import ctypes
        import uuid
        from ctypes import wintypes

        class GUID(ctypes.Structure):
            _fields_ = [
                ("Data1", wintypes.DWORD),
                ("Data2", wintypes.WORD),
                ("Data3", wintypes.WORD),
                ("Data4", ctypes.c_ubyte * 8),
            ]

        u = uuid.UUID(guid_str)
        fid = GUID.from_buffer_copy(u.bytes_le)
        out = ctypes.c_wchar_p()
        res = ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(fid), 0, None, ctypes.byref(out))
        if res == 0 and out.value:
            path = Path(out.value)
            ctypes.windll.ole32.CoTaskMemFree(out)
            if path.exists():
                return path
    except Exception:
        pass
    return fallback


def _known_folders() -> Dict[str, Path]:
    home = Path.home()
    desktop = _win_known_folder("{B4BFCC3A-DB2C-424C-B029-7FE99A87C641}", home / "Desktop")
    downloads = _win_known_folder("{374DE290-123F-4565-9164-39C4925E467B}", home / "Downloads")
    documents = _win_known_folder("{FDD39AD0-238F-46AF-ADB4-6C85480369C7}", home / "Documents")
    pictures = _win_known_folder("{33E28130-4E1E-4676-835A-98395C3BC3BB}", home / "Pictures")
    music = _win_known_folder("{4BD8D571-6D19-48D3-BE97-422220080E43}", home / "Music")
    videos = _win_known_folder("{18989B1D-99B5-455B-841C-AB7C74E4DDFC}", home / "Videos")
    return {
        "home": home,
        "user": home,
        "desktop": desktop,
        "downloads": downloads,
        "download": downloads,
        "documents": documents,
        "docs": documents,
        "pictures": pictures,
        "photos": pictures,
        "screenshots": SCREENSHOT_DIR,
        "music": music,
        "videos": videos,
        "nova": Path(__file__).resolve().parent.parent.parent,
        "jarvis": Path(__file__).resolve().parent.parent.parent,
    }


def _search_user_files(query: str, max_depth: int = 3) -> Optional[Path]:
    q = query.strip().lower()
    if not q:
        return None
    home = Path.home()
    search_roots = [
        home / "Desktop",
        home / "Downloads",
        home / "Documents",
        home / "Pictures",
        home / "Videos",
        home / "Music",
    ]
    exact: List[Path] = []
    partial: List[Path] = []

    for root in search_roots:
        if not root.exists():
            continue
        root_depth = len(root.parts)
        for current, dirs, files in os.walk(root):
            cur_path = Path(current)
            if len(cur_path.parts) - root_depth >= max_depth:
                dirs[:] = []
            # Skip noisy/hidden directories
            dirs[:] = [d for d in dirs if not d.startswith(".") and d.lower() not in {"node_modules", "__pycache__", ".venv"}]
            for name in files + dirs:
                low = name.lower()
                stem = Path(name).stem.lower()
                if low == q or stem == q:
                    exact.append(cur_path / name)
                elif q in low:
                    partial.append(cur_path / name)
            if exact:
                return exact[0]
    return partial[0] if partial else None


def open_file_or_folder(path_or_query: str) -> str:
    raw = path_or_query.strip().strip('"').strip("'")
    if not raw:
        return "Please tell me which file or folder to open."

    low = raw.lower()
    folders = _known_folders()
    if low in folders:
        target = folders[low]
        target.mkdir(parents=True, exist_ok=True) if low == "screenshots" else None
        if target.exists():
            os.startfile(str(target))  # type: ignore[attr-defined]
            return f"Opened {target}."

    # Expand environment variables & user tilde
    expanded = Path(os.path.expandvars(os.path.expanduser(raw)))
    if expanded.exists():
        os.startfile(str(expanded))  # type: ignore[attr-defined]
        return f"Opened {expanded}."

    found = _search_user_files(raw)
    if found and found.exists():
        os.startfile(str(found))  # type: ignore[attr-defined]
        return f"Opened {found}."

    return f"I couldn't find a file or folder matching '{raw}'."


def open_url(url_or_name: str, config: JarvisConfig) -> str:
    raw = url_or_name.strip()
    if not raw:
        return "Please provide a website or URL to open."

    key = raw.lower()
    shortcuts = {k.lower(): v for k, v in config.url_shortcuts.items()}
    if key in shortcuts:
        url = shortcuts[key]
    elif raw.startswith(("http://", "https://")):
        url = raw
    elif "." in raw and " " not in raw:
        url = "https://" + raw
    else:
        url = f"https://www.google.com/search?q={urllib.parse.quote_plus(raw)}"

    webbrowser.open(url)
    return f"Opened {url}."


def search_web(query: str, site: str = "google") -> str:
    q = query.strip()
    if not q:
        return "Please provide a search query."
    encoded = urllib.parse.quote_plus(q)
    site_key = (site or "google").strip().lower()
    if site_key in {"youtube", "yt"}:
        url = f"https://www.youtube.com/results?search_query={encoded}"
        label = "YouTube"
    elif site_key in {"github", "gh"}:
        url = f"https://github.com/search?q={encoded}"
        label = "GitHub"
    elif site_key in {"wikipedia", "wiki"}:
        url = f"https://en.wikipedia.org/wiki/Special:Search?search={encoded}"
        label = "Wikipedia"
    else:
        url = f"https://www.google.com/search?q={encoded}"
        label = "Google"

    webbrowser.open(url)
    return f"Searching {label} for '{q}'."
