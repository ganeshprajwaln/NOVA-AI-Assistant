from __future__ import annotations

import json
import subprocess
import threading
from typing import Dict, Optional

_PS_SMTC_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Runtime.WindowsRuntime | Out-Null
[Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager, Windows.Media.Control, ContentType = WindowsRuntime] | Out-Null
$asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
})[0]
Function Await($op, $type) {
    $netTask = $asTaskGeneric.MakeGenericMethod($type).Invoke($null, @($op))
    $netTask.Wait(3000) | Out-Null
    return $netTask.Result
}
$mgr = Await ([Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager]::RequestAsync()) ([Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager])
$sess = $mgr.GetCurrentSession()
if ($null -eq $sess) {
    Write-Output '{}'
    exit 0
}
$props = Await ($sess.TryGetMediaPropertiesAsync()) ([Windows.Media.Control.GlobalSystemMediaTransportControlsSessionMediaProperties])
$info = $sess.GetPlaybackInfo()
$out = [PSCustomObject]@{
    title = [string]$props.Title
    artist = [string]$props.Artist
    album = [string]$props.AlbumTitle
    app = [string]$sess.SourceAppUserModelId
    status = [string]$info.PlaybackStatus
}
$out | ConvertTo-Json -Compress
"""


def get_now_playing_data() -> Dict[str, str]:
    try:
        res = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", _PS_SMTC_SCRIPT],
            capture_output=True,
            text=True,
            timeout=6,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        raw = (res.stdout or "").strip()
        if not raw:
            return {}
        data = json.loads(raw)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def get_now_playing() -> str:
    data = get_now_playing_data()
    title = str(data.get("title") or "").strip()
    artist = str(data.get("artist") or "").strip()
    status = str(data.get("status") or "").strip()
    if not title:
        return "Nothing seems to be playing right now, sir."
    state_txt = "Paused" if "paused" in status.lower() else "Playing"
    if artist:
        return f"{state_txt}: {title} by {artist}."
    return f"{state_txt}: {title}."


class AudioDucker:
    """Smoothly lowers other apps' audio while N.O.V.A. speaks or listens, then restores it."""

    def __init__(self, duck_factor: float = 0.28) -> None:
        self.duck_factor = max(0.1, min(0.8, float(duck_factor)))
        self._lock = threading.Lock()
        self._saved: Dict[int, float] = {}
        self._ducked = False
        self.enabled = False

    def duck(self) -> None:
        if not self.enabled:
            return
        with self._lock:
            if self._ducked:
                return
            try:
                import os

                import comtypes
                from pycaw.pycaw import AudioUtilities

                comtypes.CoInitialize()
                my_pid = os.getpid()
                saved: Dict[int, float] = {}
                for sess in AudioUtilities.GetAllSessions():
                    proc = sess.Process
                    if proc is None or proc.pid == my_pid:
                        continue
                    try:
                        vol = sess.SimpleAudioVolume
                        cur = float(vol.GetMasterVolume())
                        if cur > 0.05:
                            saved[proc.pid] = cur
                            vol.SetMasterVolume(max(0.05, cur * self.duck_factor), None)
                    except Exception:
                        continue
                self._saved = saved
                self._ducked = True
            except Exception:
                pass

    def restore(self) -> None:
        with self._lock:
            if not self._ducked:
                return
            saved = dict(self._saved)
            self._saved.clear()
            self._ducked = False
        if not saved:
            return
        try:
            import comtypes
            from pycaw.pycaw import AudioUtilities

            comtypes.CoInitialize()
            for sess in AudioUtilities.GetAllSessions():
                proc = sess.Process
                if proc is None or proc.pid not in saved:
                    continue
                try:
                    sess.SimpleAudioVolume.SetMasterVolume(saved[proc.pid], None)
                except Exception:
                    continue
        except Exception:
            pass
