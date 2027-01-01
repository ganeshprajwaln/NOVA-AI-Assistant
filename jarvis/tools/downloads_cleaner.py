from __future__ import annotations

import os
import shutil
import time
from pathlib import Path
from typing import Dict, List, Tuple

from jarvis.tools.files_web import _known_folders
from jarvis.tools.undo import record_undo

_CATEGORY_MAP: Dict[str, Tuple[str, ...]] = {
    "Images": (".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".svg", ".ico", ".heic"),
    "Documents": (".pdf", ".doc", ".docx", ".txt", ".md", ".rtf", ".odt", ".xls", ".xlsx", ".csv", ".ppt", ".pptx"),
    "Videos": (".mp4", ".mkv", ".avi", ".mov", ".wmv", ".webm", ".flv"),
    "Audio": (".mp3", ".wav", ".flac", ".m4a", ".aac", ".ogg", ".opus"),
    "Installers": (".exe", ".msi", ".msix", ".appx", ".dmg"),
    "Archives": (".zip", ".rar", ".7z", ".tar", ".gz", ".bz2", ".xz", ".iso"),
    "Code": (".py", ".js", ".ts", ".jsx", ".tsx", ".html", ".css", ".json", ".xml", ".yaml", ".yml", ".sql", ".cs", ".cpp", ".java"),
}
_SKIP_EXTS = {".crdownload", ".part", ".tmp", ".download"}


def _category_for(path: Path) -> str:
    ext = path.suffix.lower()
    for cat, exts in _CATEGORY_MAP.items():
        if ext in exts:
            return cat
    return "Other"


def _downloads_dir() -> Path:
    return _known_folders()["downloads"]


def preview_organize_downloads() -> str:
    dl = _downloads_dir()
    if not dl.exists():
        return "Downloads folder not found."
    counts: Dict[str, int] = {}
    for entry in dl.iterdir():
        if not entry.is_file() or entry.suffix.lower() in _SKIP_EXTS or entry.name.startswith("."):
            continue
        cat = _category_for(entry)
        counts[cat] = counts.get(cat, 0) + 1
    if not counts:
        return "Your Downloads folder is already tidy."
    summary = ", ".join(f"{cnt} {cat}" for cat, cnt in sorted(counts.items()))
    return f"Ready to organize {sum(counts.values())} files: {summary}."


def _unique_dest(dest: Path) -> Path:
    if not dest.exists():
        return dest
    stem, suffix = dest.stem, dest.suffix
    i = 1
    while True:
        cand = dest.with_name(f"{stem}_{i}{suffix}")
        if not cand.exists():
            return cand
        i += 1


def organize_downloads() -> str:
    dl = _downloads_dir()
    if not dl.exists():
        return "Downloads folder not found."
    moves: List[Tuple[Path, Path]] = []
    counts: Dict[str, int] = {}
    for entry in list(dl.iterdir()):
        if not entry.is_file() or entry.suffix.lower() in _SKIP_EXTS or entry.name.startswith("."):
            continue
        cat = _category_for(entry)
        target_dir = dl / cat
        target_dir.mkdir(exist_ok=True)
        dest = _unique_dest(target_dir / entry.name)
        try:
            shutil.move(str(entry), str(dest))
            moves.append((dest, entry))
            counts[cat] = counts.get(cat, 0) + 1
        except Exception:
            continue
    if not moves:
        return "Your Downloads folder is already tidy."

    def _undo_batch(pairs=list(moves)) -> str:
        restored = 0
        for new_p, old_p in reversed(pairs):
            try:
                if new_p.exists():
                    shutil.move(str(new_p), str(_unique_dest(old_p)))
                    restored += 1
            except Exception:
                continue
        # Remove any now-empty category folders we created
        for cat in list(_CATEGORY_MAP.keys()) + ["Other"]:
            folder = dl / cat
            try:
                if folder.exists() and folder.is_dir() and not any(folder.iterdir()):
                    folder.rmdir()
            except Exception:
                pass
        return f"Restored {restored} files to Downloads."

    record_undo(f"organize {len(moves)} Downloads files", _undo_batch)
    summary = ", ".join(f"{cnt} {cat}" for cat, cnt in sorted(counts.items()))
    return f"Organized {len(moves)} files: {summary}. Say 'undo that' anytime to revert."


def _scan_old_temp_files(min_age_hours: float = 24.0) -> Tuple[List[Path], int]:
    temp_dir = Path(os.environ.get("TEMP", ""))
    if not str(temp_dir) or not temp_dir.exists():
        return ([], 0)
    cutoff = time.time() - min_age_hours * 3600
    found: List[Path] = []
    total_bytes = 0
    for root, _dirs, files in os.walk(temp_dir):
        for fn in files:
            p = Path(root) / fn
            try:
                st = p.stat()
                if st.st_mtime < cutoff:
                    found.append(p)
                    total_bytes += st.st_size
            except Exception:
                continue
    return (found, total_bytes)


def preview_temp_cleanup() -> str:
    files, total_bytes = _scan_old_temp_files(24.0)
    if not files:
        return "Temp folders are already clean."
    mb = total_bytes / (1024 * 1024)
    return f"Found {len(files)} old temp files totaling {mb:.1f} MB safe to clean."


def clean_temp_files() -> str:
    files, _ = _scan_old_temp_files(24.0)
    if not files:
        return "Temp folders are already clean."
    removed = 0
    freed = 0
    for p in files:
        try:
            sz = p.stat().st_size
            p.unlink()
            removed += 1
            freed += sz
        except Exception:
            continue
    mb = freed / (1024 * 1024)
    return f"Cleaned {removed} temp files, freeing {mb:.1f} MB."
