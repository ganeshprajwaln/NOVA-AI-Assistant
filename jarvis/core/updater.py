from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Dict, Optional, Tuple

import requests

from jarvis import __version__
from jarvis.config import DATA_DIR

GITHUB_REPO = "ganeshprajwaln/NOVA-AI-Assistant"
RELEASES_API_URL = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
UPDATES_DIR = DATA_DIR / "updates"


def _parse_version(tag: str) -> Tuple[int, ...]:
    nums = re.findall(r"\d+", str(tag or ""))
    return tuple(int(n) for n in nums[:4]) if nums else (0,)


def _inject_truststore() -> None:
    try:
        import truststore

        truststore.inject_into_ssl()
    except Exception:
        pass


def fetch_latest_release(timeout: float = 8.0) -> Optional[Dict[str, object]]:
    """Fetch latest published GitHub release metadata, or None on error."""
    _inject_truststore()
    try:
        resp = requests.get(
            RELEASES_API_URL,
            headers={"Accept": "application/vnd.github+json", "User-Agent": "NOVA-Desktop-Updater"},
            timeout=timeout,
        )
        if resp.status_code != 200:
            return None
        data = resp.json()
        if not isinstance(data, dict):
            return None
        tag = str(data.get("tag_name", "")).strip()
        assets = data.get("assets") or []
        installer_url = ""
        installer_name = ""
        installer_size = 0
        for asset in assets:
            if not isinstance(asset, dict):
                continue
            name = str(asset.get("name", ""))
            if name.lower().endswith(".exe"):
                installer_url = str(asset.get("browser_download_url", ""))
                installer_name = name
                installer_size = int(asset.get("size") or 0)
                break
        return {
            "tag": tag,
            "name": str(data.get("name") or tag),
            "url": str(data.get("html_url") or f"https://github.com/{GITHUB_REPO}/releases"),
            "notes": str(data.get("body") or "").strip(),
            "installer_url": installer_url,
            "installer_name": installer_name,
            "installer_size": installer_size,
            "is_newer": _parse_version(tag) > _parse_version(__version__),
            "current_version": __version__,
        }
    except Exception:
        return None


def check_for_updates(timeout: float = 8.0) -> str:
    info = fetch_latest_release(timeout=timeout)
    if info is None:
        return "Couldn't reach GitHub to check for updates right now."
    if info["is_newer"]:
        return f"Update {info['tag']} is available (you're on v{__version__}). Say 'download update' to grab it."
    return f"N.O.V.A. is up to date on version {__version__}."


def download_latest_update(timeout: float = 180.0) -> str:
    info = fetch_latest_release(timeout=10.0)
    if info is None:
        return "Couldn't reach GitHub to fetch the latest release."
    if not info["is_newer"]:
        return f"You're already on the latest version ({__version__})."
    url = str(info.get("installer_url") or "")
    name = str(info.get("installer_name") or f"NOVA_Setup_{info['tag']}.exe")
    if not url:
        return f"Update {info['tag']} is available at {info['url']}, but no installer asset was found."
    try:
        _inject_truststore()
        UPDATES_DIR.mkdir(parents=True, exist_ok=True)
        out_path: Path = UPDATES_DIR / name
        with requests.get(url, stream=True, timeout=timeout) as resp:
            resp.raise_for_status()
            with open(out_path, "wb") as f:
                for chunk in resp.iter_content(chunk_size=1024 * 256):
                    if chunk:
                        f.write(chunk)
        return f"Downloaded {name} ({out_path.stat().st_size // (1024 * 1024)} MB). Saved to your NOVA updates folder."
    except Exception as exc:
        return f"Update download failed: {exc}"


def find_downloaded_installer() -> Optional[Path]:
    """Return the newest downloaded NOVA installer .exe in UPDATES_DIR, if any."""
    if not UPDATES_DIR.exists():
        return None
    exes = sorted(UPDATES_DIR.glob("*.exe"), key=lambda p: p.stat().st_mtime, reverse=True)
    return exes[0] if exes else None


def install_update_and_restart(installer_path: str = "", silent: bool = True) -> str:
    """Launch the downloaded installer to update N.O.V.A. and restart cleanly."""
    import subprocess
    import sys

    target: Optional[Path] = Path(installer_path) if installer_path.strip() else find_downloaded_installer()
    if target is None or not target.exists():
        res = download_latest_update()
        target = find_downloaded_installer()
        if target is None or not target.exists():
            return res

    if sys.platform != "win32":
        return f"Installer ready at {target}."

    args = [str(target)]
    if silent:
        args.extend(["/SILENT", "/CLOSEAPPLICATIONS", "/RESTARTAPPLICATIONS"])
    try:
        subprocess.Popen(args, close_fds=True)
        return f"Launching {target.name} to install the update and restart N.O.V.A., sir."
    except Exception as exc:
        return f"Couldn't launch installer: {exc}"
