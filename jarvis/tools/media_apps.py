from __future__ import annotations

import re
import urllib.parse
import webbrowser
from typing import List

import requests

_YT_WATCH_RE = re.compile(r'"videoId":"([a-zA-Z0-9_-]{11})"')


def _matching_sessions(app_name: str):
    import comtypes
    from pycaw.pycaw import AudioUtilities

    comtypes.CoInitialize()
    key = app_name.strip().lower().removesuffix(".exe").replace(" ", "")
    sessions = AudioUtilities.GetAllSessions()
    matched = []
    for s in sessions:
        if s.Process is None:
            continue
        try:
            pname = s.Process.name().lower()
            stem = pname.removesuffix(".exe").replace(" ", "")
            # Friendly aliases
            if key in {"googlechrome", "chrome"} and "chrome" in stem:
                matched.append((s.Process.name(), s))
            elif key in {"edge", "msedge", "microsoftedge"} and "msedge" in stem:
                matched.append((s.Process.name(), s))
            elif key and (key == stem or key in stem):
                matched.append((s.Process.name(), s))
        except Exception:
            continue
    return matched


def list_audio_apps() -> str:
    try:
        import comtypes
        from pycaw.pycaw import AudioUtilities

        comtypes.CoInitialize()
        names: List[str] = []
        seen = set()
        for s in AudioUtilities.GetAllSessions():
            if s.Process is None:
                continue
            try:
                pname = s.Process.name().removesuffix(".exe")
                if pname.lower() in seen:
                    continue
                seen.add(pname.lower())
                vol = int(round(s.SimpleAudioVolume.GetMasterVolume() * 100))
                muted = " (muted)" if s.SimpleAudioVolume.GetMute() else ""
                names.append(f"{pname}: {vol}%{muted}")
            except Exception:
                continue
        if not names:
            return "No active audio apps found."
        return "Audio apps: " + ", ".join(sorted(names))
    except Exception as exc:
        return f"Couldn't inspect audio sessions: {exc}"


def set_app_volume(app_name: str, level: int) -> str:
    clamped = max(0, min(100, int(level)))
    try:
        matches = _matching_sessions(app_name)
        if not matches:
            return f"No active audio session found for '{app_name}'. Make sure it is open or playing audio."
        names = set()
        for pname, session in matches:
            session.SimpleAudioVolume.SetMasterVolume(clamped / 100.0, None)
            if clamped > 0:
                session.SimpleAudioVolume.SetMute(0, None)
            names.add(pname.removesuffix(".exe"))
        return f"Set {', '.join(sorted(names))} volume to {clamped}%."
    except Exception as exc:
        return f"Couldn't set volume for '{app_name}': {exc}"


def mute_app(app_name: str, muted: bool) -> str:
    try:
        matches = _matching_sessions(app_name)
        if not matches:
            return f"No active audio session found for '{app_name}'."
        names = set()
        for pname, session in matches:
            session.SimpleAudioVolume.SetMute(1 if muted else 0, None)
            names.add(pname.removesuffix(".exe"))
        verb = "Muted" if muted else "Unmuted"
        return f"{verb} {', '.join(sorted(names))}."
    except Exception as exc:
        return f"Couldn't change mute state for '{app_name}': {exc}"


def play_youtube(query: str) -> str:
    q = (query or "").strip()
    if not q:
        return "Please tell me what to play on YouTube."
    search_url = f"https://www.youtube.com/results?search_query={urllib.parse.quote_plus(q)}"
    try:
        resp = requests.get(
            search_url,
            headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"},
            timeout=6.0,
        )
        if resp.status_code == 200:
            ids = _YT_WATCH_RE.findall(resp.text)
            if ids:
                vid_url = f"https://www.youtube.com/watch?v={ids[0]}&autoplay=1"
                webbrowser.open(vid_url)
                return f"Playing '{q}' on YouTube."
    except Exception:
        pass
    webbrowser.open(search_url)
    return f"Opened YouTube search for '{q}'."
