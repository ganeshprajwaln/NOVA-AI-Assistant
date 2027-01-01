from __future__ import annotations

import os
import shutil
import subprocess
import zipfile
from pathlib import Path
from typing import List

import psutil

from jarvis.tools.apps import PROTECTED_PROCESSES
from jarvis.tools.files_web import _known_folders
from jarvis.tools.undo import record_undo


def _resolve_path(raw: str) -> Path:
    text = (raw or "").strip().strip('"').strip("'")
    low = text.lower()
    folders = _known_folders()
    if low in folders:
        return folders[low]
    # Handle alias subpaths like "downloads/report.pdf" or "desktop\test"
    for alias, base in folders.items():
        for sep in ("/", "\\"):
            prefix = alias + sep
            if low.startswith(prefix):
                return base / text[len(prefix) :]
    return Path(os.path.expandvars(os.path.expanduser(text)))


def run_shell_command(command: str, timeout: int = 20) -> str:
    cmd = (command or "").strip()
    if not cmd:
        return "Please provide a PowerShell command to run."
    try:
        res = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", cmd],
            capture_output=True,
            text=True,
            timeout=max(2, min(60, int(timeout))),
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        out = (res.stdout or "").strip()
        err = (res.stderr or "").strip()
        combined = out or err or "(no output)"
        if len(combined) > 700:
            combined = combined[:700] + "\n... (truncated)"
        if res.returncode == 0:
            return f"Command succeeded: {combined}"
        return f"Command exited with code {res.returncode}: {combined}"
    except subprocess.TimeoutExpired:
        return f"Command timed out after {timeout} seconds."
    except Exception as exc:
        return f"Couldn't run command: {exc}"


def _friendly_folder_name(path: Path) -> str:
    folders = _known_folders()
    resolved = path.resolve()
    for label in ("desktop", "downloads", "documents", "pictures", "music", "videos", "screenshots"):
        if resolved == folders[label].resolve():
            return label.title()
    return path.name or str(path)


def _short_name(name: str, max_len: int = 26) -> str:
    return name if len(name) <= max_len else name[: max_len - 1].rstrip() + "…"


def manage_file(action: str, source: str, destination: str = "", content: str = "") -> str:
    act = (action or "").strip().lower().replace("-", "_").replace(" ", "_")
    src = _resolve_path(source)
    dst = _resolve_path(destination) if destination.strip() else None

    try:
        if act in {"list", "ls", "dir"}:
            if not src.exists():
                return f"Folder not found: {src.name}."
            if not src.is_dir():
                return f"{src.name} is not a folder."
            items = sorted(src.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower()))
            label = _friendly_folder_name(src)
            if not items:
                return f"{label} is empty."
            preview = [_short_name(p.name) for p in items[:5]]
            extra = f" and {len(items) - 5} more" if len(items) > 5 else ""
            return f"{label} has {len(items)} items: {', '.join(preview)}{extra}."

        if act in {"create_folder", "mkdir", "new_folder"}:
            existed = src.exists()
            src.mkdir(parents=True, exist_ok=True)
            if not existed:
                target_rm = src
                record_undo(
                    f"create folder '{target_rm.name}'",
                    lambda p=target_rm: (shutil.rmtree(p), f"Removed folder '{p.name}'.")[1]
                    if p.exists() and not any(p.iterdir())
                    else f"Folder '{p.name}' is not empty, kept it safe.",
                )
            parent_label = _friendly_folder_name(src.parent)
            return f"Created folder '{src.name}' in {parent_label}."

        if act in {"create_file", "write_file", "new_file"}:
            existed = src.exists()
            src.parent.mkdir(parents=True, exist_ok=True)
            src.write_text(content or "", encoding="utf-8")
            if not existed:
                target_rm = src
                record_undo(
                    f"create file '{target_rm.name}'",
                    lambda p=target_rm: (p.unlink(), f"Removed file '{p.name}'.")[1]
                    if p.exists()
                    else "File already gone.",
                )
            parent_label = _friendly_folder_name(src.parent)
            return f"Created file '{src.name}' in {parent_label}."

        if act in {"rename", "move"}:
            if not src.exists():
                return f"Couldn't find '{src.name}'."
            if dst is None:
                return "Please specify the destination or new name."
            if act == "rename" and not dst.is_absolute() and len(dst.parts) == 1:
                dst = src.parent / dst.name
            dst.parent.mkdir(parents=True, exist_ok=True)
            orig_src = src
            final_dst = dst
            shutil.move(str(orig_src), str(final_dst))
            record_undo(
                f"move '{orig_src.name}'",
                lambda a=final_dst, b=orig_src: (shutil.move(str(a), str(b)), f"Moved '{a.name}' back.")[1]
                if a.exists()
                else "Moved item not found.",
            )
            return f"Moved '{src.name}' to {_friendly_folder_name(dst.parent)}."

        if act == "copy":
            if not src.exists():
                return f"Couldn't find '{src.name}'."
            if dst is None:
                return "Please specify a destination."
            dst.parent.mkdir(parents=True, exist_ok=True)
            if src.is_dir():
                shutil.copytree(src, dst, dirs_exist_ok=True)
            else:
                shutil.copy2(src, dst)
            return f"Copied '{src.name}'."

        if act == "zip":
            if not src.exists():
                return f"Couldn't find '{src.name}'."
            out_zip = dst if (dst and dst.suffix.lower() == ".zip") else src.with_suffix(".zip")
            with zipfile.ZipFile(out_zip, "w", zipfile.ZIP_DEFLATED) as zf:
                if src.is_dir():
                    for file_path in src.rglob("*"):
                        if file_path.is_file():
                            zf.write(file_path, file_path.relative_to(src.parent))
                else:
                    zf.write(src, src.name)
            return f"Zipped '{src.name}' to '{out_zip.name}'."

        if act == "unzip":
            if not src.exists() or not src.is_file():
                return f"Archive '{src.name}' not found."
            target_dir = dst if dst else src.with_suffix("")
            target_dir.mkdir(parents=True, exist_ok=True)
            with zipfile.ZipFile(src, "r") as zf:
                base_resolved = target_dir.resolve()
                for member in zf.namelist():
                    dest_path = (base_resolved / member).resolve()
                    if not str(dest_path).startswith(str(base_resolved)):
                        return "Blocked unsafe paths inside archive."
                zf.extractall(target_dir)
            return f"Unzipped '{src.name}'."

        if act == "delete":
            if not src.exists():
                return f"Couldn't find '{src.name}'."
            if src.is_dir():
                shutil.rmtree(src)
            else:
                src.unlink()
            return f"Deleted '{src.name}'."

        return f"Unknown file action '{action}'."
    except Exception as exc:
        return f"Couldn't {act.replace('_', ' ')}: {exc}"


def list_top_processes(sort_by: str = "ram", limit: int = 3) -> str:
    sort_key = (sort_by or "ram").strip().lower()
    procs: List[dict] = []
    if sort_key == "cpu":
        live = []
        for p in psutil.process_iter(["pid", "name", "memory_info"]):
            try:
                p.cpu_percent(interval=None)
                live.append(p)
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                pass
        import time

        time.sleep(0.25)
        for p in live:
            try:
                name = (p.name() or "unknown").removesuffix(".exe")
                if name.lower() in {"system idle process", "idle"}:
                    continue
                cpu = p.cpu_percent(interval=None)
                mem_mb = (p.memory_info().rss or 0) / (1024 * 1024)
                procs.append({"name": name, "cpu": cpu, "mem_mb": mem_mb})
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                pass
        procs.sort(key=lambda x: x["cpu"], reverse=True)
        top = procs[: max(1, min(6, int(limit)))]
        if not top:
            return "Couldn't read CPU usage."
        parts = [f"{p['name']} at {p['cpu']:.0f}%" for p in top]
        return "Top CPU: " + ", ".join(parts) + "."

    for p in psutil.process_iter(["name", "memory_info"]):
        try:
            mem_mb = (p.info["memory_info"].rss or 0) / (1024 * 1024)
            name = (p.info["name"] or "unknown").removesuffix(".exe")
            procs.append({"name": name, "mem_mb": mem_mb})
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    procs.sort(key=lambda x: x["mem_mb"], reverse=True)
    top = procs[: max(1, min(6, int(limit)))]
    if not top:
        return "Couldn't read RAM usage."
    parts = []
    for p in top:
        mb = p["mem_mb"]
        amt = f"{mb / 1024:.1f} GB" if mb >= 1024 else f"{mb:.0f} MB"
        parts.append(f"{p['name']} ({amt})")
    return "Top RAM: " + ", ".join(parts) + "."


def kill_process(pid_or_name: str) -> str:
    raw = str(pid_or_name or "").strip()
    if not raw:
        return "Please specify a PID or process name."

    matched: List[psutil.Process] = []
    if raw.isdigit():
        pid = int(raw)
        try:
            proc = psutil.Process(pid)
            if proc.name().lower() in PROTECTED_PROCESSES:
                return f"Refused to terminate protected system process '{proc.name()}'."
            matched.append(proc)
        except psutil.NoSuchProcess:
            return f"No running process found with PID {pid}."
        except psutil.AccessDenied:
            return f"Access denied for PID {pid}."
    else:
        key = raw.lower().removesuffix(".exe")
        for p in psutil.process_iter(["pid", "name"]):
            try:
                pname = (p.info["name"] or "").lower()
                if pname in PROTECTED_PROCESSES:
                    continue
                if key == pname.removesuffix(".exe") or (len(key) >= 3 and key in pname):
                    matched.append(p)
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue

    if not matched:
        return f"No killable process matched '{raw}'."

    killed = []
    for p in matched:
        try:
            name = f"{p.name()} ({p.pid})"
            p.terminate()
            killed.append(name)
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    if not killed:
        return f"Windows denied permission to terminate '{raw}'."
    return f"Terminated: {', '.join(killed)}."
