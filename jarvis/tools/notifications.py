from __future__ import annotations

import json
import subprocess
import threading
import time
from typing import Callable, Dict, List, Optional, Set

_PS_POLL_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Runtime.WindowsRuntime | Out-Null
[Windows.UI.Notifications.Management.UserNotificationListener, Windows.UI.Notifications, ContentType = WindowsRuntime] | Out-Null
[Windows.UI.Notifications.NotificationKinds, Windows.UI.Notifications, ContentType = WindowsRuntime] | Out-Null
$listener = [Windows.UI.Notifications.Management.UserNotificationListener]::Current
$asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
})[0]
Function Await($op, $type) {
    $netTask = $asTaskGeneric.MakeGenericMethod($type).Invoke($null, @($op))
    $netTask.Wait(4000) | Out-Null
    return $netTask.Result
}
$access = Await ($listener.RequestAccessAsync()) ([Windows.UI.Notifications.Management.UserNotificationListenerAccessStatus])
if ($access -ne 'Allowed') {
    Write-Output 'ACCESS_DENIED'
    exit 0
}
$notifs = Await ($listener.GetNotificationsAsync([Windows.UI.Notifications.NotificationKinds]::Toast)) ([System.Collections.Generic.IReadOnlyList[Windows.UI.Notifications.UserNotification]])
$out = @()
foreach ($n in $notifs) {
    $app = $n.AppInfo.DisplayInfo.DisplayName
    $texts = @()
    foreach ($b in $n.Notification.Visual.Bindings) {
        foreach ($t in $b.GetTextElements()) {
            if ($t.Text) { $texts += $t.Text }
        }
    }
    if ($texts.Count -gt 0) {
        $out += [PSCustomObject]@{ id = [string]$n.Id; app = [string]$app; text = ($texts -join ' - ') }
    }
}
$out | ConvertTo-Json -Compress
"""


def fetch_toast_notifications() -> tuple[str, List[Dict[str, str]]]:
    """Return ('ok'|'denied'|'error', list of {id, app, text})."""
    try:
        res = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", _PS_POLL_SCRIPT],
            capture_output=True,
            text=True,
            timeout=10,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        out = (res.stdout or "").strip()
        if out == "ACCESS_DENIED":
            return ("denied", [])
        if not out:
            return ("ok", [])
        data = json.loads(out)
        if isinstance(data, dict):
            data = [data]
        if isinstance(data, list):
            return ("ok", [x for x in data if isinstance(x, dict)])
        return ("ok", [])
    except Exception:
        return ("error", [])


def read_notifications_now(limit: int = 4) -> str:
    status, items = fetch_toast_notifications()
    if status == "denied":
        return "Notification access is blocked. Enable it in Windows Settings under Privacy, Notifications."
    if status == "error":
        return "Couldn't read Windows notifications right now."
    if not items:
        return "No new notifications, sir."
    snippets = []
    for it in items[-max(1, min(6, int(limit))):]:
        app = str(it.get("app") or "App").strip()
        txt = " ".join(str(it.get("text") or "").split())[:65]
        snippets.append(f"{app}: {txt}")
    return "Notifications: " + " | ".join(snippets) + "."


class NotificationWatcher:
    """Optionally reads new Windows toast notifications aloud with mute/snooze support."""

    def __init__(self, on_notification: Optional[Callable[[str], None]] = None) -> None:
        self.on_notification = on_notification
        self.enabled = False
        self._muted_until = 0.0
        self._seen: Set[str] = set()
        self._seeded = False
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None

    def set_enabled(self, enabled: bool) -> str:
        self.enabled = bool(enabled)
        if self.enabled:
            self.start()
            return "Live notification reader enabled, sir."
        return "Live notification reader disabled."

    def mute_for(self, minutes: int = 60) -> str:
        mins = max(1, min(720, int(minutes)))
        self._muted_until = time.time() + mins * 60
        return f"Notifications muted for {mins} minutes."

    def unmute(self) -> str:
        self._muted_until = 0.0
        return "Notifications unmuted."

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def _loop(self) -> None:
        while not self._stop.is_set():
            if not self.enabled or time.time() < self._muted_until:
                if self._stop.wait(8.0):
                    break
                continue
            status, items = fetch_toast_notifications()
            if status == "ok":
                current_ids = {str(x.get("id", "")) for x in items if x.get("id")}
                if not self._seeded:
                    self._seen = current_ids
                    self._seeded = True
                else:
                    for it in items:
                        nid = str(it.get("id", ""))
                        if not nid or nid in self._seen:
                            continue
                        self._seen.add(nid)
                        app = str(it.get("app") or "Notification").strip()
                        txt = " ".join(str(it.get("text") or "").split())[:90]
                        if self.on_notification and txt:
                            try:
                                self.on_notification(f"{app} says: {txt}")
                            except Exception:
                                pass
                    if len(self._seen) > 300:
                        self._seen = current_ids
            elif status == "denied":
                self.enabled = False
            if self._stop.wait(10.0):
                break
