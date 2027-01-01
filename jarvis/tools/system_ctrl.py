from __future__ import annotations

import ctypes
import os
import subprocess
import time
from datetime import datetime
from pathlib import Path
from typing import Dict, Optional

import psutil
from PIL import ImageGrab

from jarvis.config import SCREENSHOT_DIR
from jarvis.tools.undo import record_undo

# Virtual key codes for Windows media & shell keys
VK_MEDIA_NEXT_TRACK = 0xB0
VK_MEDIA_PREV_TRACK = 0xB1
VK_MEDIA_STOP = 0xB2
VK_MEDIA_PLAY_PAUSE = 0xB3
VK_VOLUME_MUTE = 0xAD
VK_VOLUME_DOWN = 0xAE
VK_VOLUME_UP = 0xAF
VK_LWIN = 0x5B
VK_D = 0x44
VK_M = 0x4D
KEYEVENTF_KEYUP = 0x0002


def _tap_key(vk: int) -> None:
    user32 = ctypes.windll.user32
    user32.keybd_event(vk, 0, 0, 0)
    time.sleep(0.02)
    user32.keybd_event(vk, 0, KEYEVENTF_KEYUP, 0)


def _get_volume_endpoint():
    import comtypes
    from pycaw.pycaw import AudioUtilities

    comtypes.CoInitialize()
    speakers = AudioUtilities.GetSpeakers()
    # pycaw 2025+ exposes EndpointVolume directly on AudioDevice; older versions need Activate
    if hasattr(speakers, "EndpointVolume"):
        return speakers.EndpointVolume
    from ctypes import POINTER, cast
    from comtypes import CLSCTX_ALL
    from pycaw.pycaw import IAudioEndpointVolume

    interface = speakers.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
    return cast(interface, POINTER(IAudioEndpointVolume))


def get_volume_info() -> Dict[str, Optional[object]]:
    try:
        endpoint = _get_volume_endpoint()
        level = int(round(endpoint.GetMasterVolumeLevelScalar() * 100))
        muted = bool(endpoint.GetMute())
        return {"level": level, "muted": muted}
    except Exception:
        return {"level": None, "muted": None}


def get_volume() -> str:
    info = get_volume_info()
    if info["level"] is None:
        return "I couldn't read the system volume right now."
    mute_note = " (muted)" if info["muted"] else ""
    return f"Volume is at {info['level']}%{mute_note}."


def set_volume(level: int, _record_undo: bool = True) -> str:
    clamped = max(0, min(100, int(level)))
    try:
        endpoint = _get_volume_endpoint()
        prev = int(round(endpoint.GetMasterVolumeLevelScalar() * 100))
        endpoint.SetMasterVolumeLevelScalar(clamped / 100.0, None)
        if clamped > 0 and endpoint.GetMute():
            endpoint.SetMute(0, None)
        if _record_undo and prev != clamped:
            record_undo(f"set volume to {clamped}%", lambda p=prev: set_volume(p, _record_undo=False))
        return f"Volume set to {clamped}%."
    except Exception as exc:
        return f"Couldn't set volume: {exc}"


def adjust_volume(delta: int) -> str:
    info = get_volume_info()
    if info["level"] is None:
        # Hardware key fallback
        steps = max(1, min(10, abs(int(delta)) // 2))
        vk = VK_VOLUME_UP if delta >= 0 else VK_VOLUME_DOWN
        for _ in range(steps):
            _tap_key(vk)
        return f"Adjusted volume {'up' if delta >= 0 else 'down'}."
    new_level = max(0, min(100, int(info["level"]) + int(delta)))
    return set_volume(new_level)


def set_mute(muted: bool, _record_undo: bool = True) -> str:
    try:
        endpoint = _get_volume_endpoint()
        prev = bool(endpoint.GetMute())
        endpoint.SetMute(1 if muted else 0, None)
        if _record_undo and prev != bool(muted):
            record_undo("mute audio" if muted else "unmute audio", lambda p=prev: set_mute(p, _record_undo=False))
        return "Audio muted." if muted else "Audio unmuted."
    except Exception:
        _tap_key(VK_VOLUME_MUTE)
        return "Toggled audio mute."


def media_control(action: str) -> str:
    act = action.strip().lower().replace("-", "_").replace(" ", "_")
    mapping = {
        "play": (VK_MEDIA_PLAY_PAUSE, "Toggled play/pause."),
        "pause": (VK_MEDIA_PLAY_PAUSE, "Toggled play/pause."),
        "play_pause": (VK_MEDIA_PLAY_PAUSE, "Toggled play/pause."),
        "toggle": (VK_MEDIA_PLAY_PAUSE, "Toggled play/pause."),
        "next": (VK_MEDIA_NEXT_TRACK, "Skipped to next track."),
        "next_track": (VK_MEDIA_NEXT_TRACK, "Skipped to next track."),
        "previous": (VK_MEDIA_PREV_TRACK, "Went to previous track."),
        "prev": (VK_MEDIA_PREV_TRACK, "Went to previous track."),
        "previous_track": (VK_MEDIA_PREV_TRACK, "Went to previous track."),
        "stop": (VK_MEDIA_STOP, "Stopped media playback."),
    }
    if act not in mapping:
        return f"Unknown media action '{action}'. Use play_pause, next, previous, or stop."
    vk, msg = mapping[act]
    _tap_key(vk)
    return msg


def get_brightness_value() -> Optional[int]:
    try:
        import screen_brightness_control as sbc

        vals = sbc.get_brightness()
        if isinstance(vals, list) and vals:
            return int(vals[0])
        if isinstance(vals, (int, float)):
            return int(vals)
    except Exception:
        return None
    return None


def get_brightness() -> str:
    val = get_brightness_value()
    if val is None:
        return "Brightness control is unavailable on this display (external desktop monitors often don't expose DDC/CI)."
    return f"Screen brightness is at {val}%."


def set_brightness(level: int, _record_undo: bool = True) -> str:
    clamped = max(0, min(100, int(level)))
    try:
        import screen_brightness_control as sbc

        prev = get_brightness_value()
        sbc.set_brightness(clamped)
        if _record_undo and prev is not None and prev != clamped:
            record_undo(
                f"set brightness to {clamped}%",
                lambda p=prev: set_brightness(p, _record_undo=False),
            )
        return f"Screen brightness set to {clamped}%."
    except Exception as exc:
        return f"Couldn't change screen brightness on this display ({exc})."


def adjust_brightness(delta: int) -> str:
    current = get_brightness_value()
    if current is None:
        return "Brightness control is unavailable on this display."
    return set_brightness(current + int(delta))


def take_screenshot(name: str = "", open_after: bool = False) -> str:
    SCREENSHOT_DIR.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    safe_name = "".join(c for c in name.strip() if c.isalnum() or c in ("-", "_", " ")).strip()
    filename = f"{safe_name}_{ts}.png" if safe_name else f"nova_screenshot_{ts}.png"
    out_path = SCREENSHOT_DIR / filename

    try:
        img = ImageGrab.grab(all_screens=True)
        img.save(str(out_path), "PNG")
    except Exception:
        img = ImageGrab.grab()
        img.save(str(out_path), "PNG")

    if open_after:
        try:
            os.startfile(str(out_path))  # type: ignore[attr-defined]
        except Exception:
            pass
    return "Screenshot saved."


def get_recycle_bin_info() -> Dict[str, int]:
    """Return current item count and total bytes in the Windows Recycle Bin."""
    import ctypes.wintypes as wintypes

    class SHQUERYRBINFO(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.DWORD),
            ("i64Size", ctypes.c_int64),
            ("i64NumItems", ctypes.c_int64),
        ]

    info = SHQUERYRBINFO()
    info.cbSize = ctypes.sizeof(SHQUERYRBINFO)
    fn = ctypes.windll.shell32.SHQueryRecycleBinW
    fn.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(SHQUERYRBINFO)]
    fn.restype = ctypes.c_long
    hr = fn(None, ctypes.byref(info))
    if hr != 0:
        return {"items": -1, "bytes": -1}
    return {"items": int(info.i64NumItems), "bytes": int(info.i64Size)}


def _empty_recycle_bin() -> str:
    import ctypes.wintypes as wintypes

    try:
        import pythoncom

        pythoncom.CoInitialize()
    except Exception:
        pass

    before = get_recycle_bin_info()
    if before["items"] == 0:
        return "Recycle bin is already empty."

    SHERB_NOCONFIRMATION = 0x00000001
    SHERB_NOPROGRESSUI = 0x00000002
    SHERB_NOSOUND = 0x00000004
    flags = SHERB_NOCONFIRMATION | SHERB_NOPROGRESSUI | SHERB_NOSOUND

    fn = ctypes.windll.shell32.SHEmptyRecycleBinW
    fn.argtypes = [wintypes.HWND, wintypes.LPCWSTR, wintypes.DWORD]
    fn.restype = ctypes.c_long
    hr = fn(None, None, flags)

    # Verify via SHQueryRecycleBinW instead of blindly trusting return code
    after = get_recycle_bin_info()
    if after["items"] == 0:
        if before["items"] > 0:
            return f"Recycle bin emptied ({before['items']} item(s) removed)."
        return "Recycle bin emptied."

    # Fallback: PowerShell Clear-RecycleBin handles some shell/drive edge cases better
    ps_res = subprocess.run(
        [
            "powershell.exe",
            "-NoProfile",
            "-NonInteractive",
            "-Command",
            "Clear-RecycleBin -Force -ErrorAction SilentlyContinue",
        ],
        capture_output=True,
        text=True,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    after2 = get_recycle_bin_info()
    if after2["items"] == 0:
        if before["items"] > 0:
            return f"Recycle bin emptied ({before['items']} item(s) removed)."
        return "Recycle bin emptied."

    err_detail = ps_res.stderr.strip() or f"HRESULT 0x{hr & 0xFFFFFFFF:08X}"
    return (
        f"Couldn't fully empty the Recycle Bin — {after2['items']} item(s) remain "
        f"({err_detail}). Some files may be locked, in use, or require admin permission."
    )


def system_action(action: str) -> str:
    act = action.strip().lower().replace("-", "_").replace(" ", "_")

    if act in {"lock", "lock_pc", "lock_screen"}:
        ctypes.windll.user32.LockWorkStation()
        return "PC locked."

    if act in {"sleep", "suspend"}:
        ctypes.windll.powrprof.SetSuspendState(0, 1, 0)
        return "Putting PC to sleep."

    if act in {"show_desktop", "minimize_all", "desktop"}:
        user32 = ctypes.windll.user32
        user32.keybd_event(VK_LWIN, 0, 0, 0)
        user32.keybd_event(VK_D, 0, 0, 0)
        time.sleep(0.03)
        user32.keybd_event(VK_D, 0, KEYEVENTF_KEYUP, 0)
        user32.keybd_event(VK_LWIN, 0, KEYEVENTF_KEYUP, 0)
        return "Showing desktop."

    if act == "minimize_windows":
        user32 = ctypes.windll.user32
        user32.keybd_event(VK_LWIN, 0, 0, 0)
        user32.keybd_event(VK_M, 0, 0, 0)
        time.sleep(0.03)
        user32.keybd_event(VK_M, 0, KEYEVENTF_KEYUP, 0)
        user32.keybd_event(VK_LWIN, 0, KEYEVENTF_KEYUP, 0)
        return "Minimized all windows."

    if act in {"empty_recycle_bin", "clear_recycle_bin"}:
        return _empty_recycle_bin()

    if act == "shutdown":
        subprocess.Popen(["shutdown", "/s", "/t", "10"], creationflags=subprocess.CREATE_NO_WINDOW)
        return "Shutdown scheduled in 10 seconds. Say 'cancel shutdown' to abort."

    if act == "restart":
        subprocess.Popen(["shutdown", "/r", "/t", "10"], creationflags=subprocess.CREATE_NO_WINDOW)
        return "Restart scheduled in 10 seconds. Say 'cancel shutdown' to abort."

    if act in {"cancel_shutdown", "abort_shutdown", "cancel_restart"}:
        subprocess.run(["shutdown", "/a"], capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)
        return "Cancelled any pending shutdown or restart."

    return f"Unknown system action '{action}'."


_GPU_CACHE: Dict[str, object] = {"ts": 0.0, "data": None}


def get_gpu_stats() -> Optional[Dict[str, object]]:
    """Return cached NVIDIA GPU utilization/temp/VRAM via nvidia-smi, or None if unavailable."""
    now = time.monotonic()
    if now - float(_GPU_CACHE["ts"]) < 3.0:
        return _GPU_CACHE["data"]  # type: ignore[return-value]
    result: Optional[Dict[str, object]] = None
    try:
        res = subprocess.run(
            [
                "nvidia-smi",
                "--query-gpu=name,utilization.gpu,temperature.gpu,memory.used,memory.total",
                "--format=csv,noheader,nounits",
            ],
            capture_output=True,
            text=True,
            timeout=2.5,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        if res.returncode == 0 and res.stdout.strip():
            parts = [p.strip() for p in res.stdout.strip().splitlines()[0].split(",")]
            if len(parts) >= 5:
                result = {
                    "name": parts[0],
                    "gpu_percent": int(round(float(parts[1]))),
                    "gpu_temp": int(round(float(parts[2]))),
                    "vram_used_mb": int(round(float(parts[3]))),
                    "vram_total_mb": int(round(float(parts[4]))),
                }
    except Exception:
        result = None
    _GPU_CACHE["ts"] = now
    _GPU_CACHE["data"] = result
    return result


def get_system_status_data() -> Dict[str, object]:
    cpu = psutil.cpu_percent(interval=None)
    vm = psutil.virtual_memory()
    disk = psutil.disk_usage(os.environ.get("SystemDrive", "C:\\") + "\\")
    battery = psutil.sensors_battery()
    vol = get_volume_info()
    gpu = get_gpu_stats()
    uptime_s = max(0, int(time.time() - psutil.boot_time()))
    hours, rem = divmod(uptime_s, 3600)
    minutes, _ = divmod(rem, 60)

    active_window = ""
    try:
        import win32gui

        active_window = win32gui.GetWindowText(win32gui.GetForegroundWindow()).strip()
    except Exception:
        pass

    return {
        "cpu_percent": round(cpu, 1),
        "ram_percent": round(vm.percent, 1),
        "ram_used_gb": round(vm.used / (1024**3), 1),
        "ram_total_gb": round(vm.total / (1024**3), 1),
        "disk_percent": round(disk.percent, 1),
        "disk_free_gb": round(disk.free / (1024**3), 1),
        "battery_percent": round(battery.percent) if battery else None,
        "battery_plugged": battery.power_plugged if battery else None,
        "volume_percent": vol["level"],
        "volume_muted": vol["muted"],
        "gpu_percent": gpu["gpu_percent"] if gpu else None,
        "gpu_temp": gpu["gpu_temp"] if gpu else None,
        "gpu_name": gpu["name"] if gpu else None,
        "vram_used_mb": gpu["vram_used_mb"] if gpu else None,
        "vram_total_mb": gpu["vram_total_mb"] if gpu else None,
        "uptime": f"{hours}h {minutes}m",
        "active_window": active_window,
    }


def get_system_status() -> str:
    data = get_system_status_data()
    cpu = round(float(data["cpu_percent"]))
    ram = round(float(data["ram_percent"]))
    disk_free = round(float(data["disk_free_gb"]))
    parts = [f"CPU is {cpu}%", f"RAM is {ram}%", f"{disk_free} GB free"]
    if data["battery_percent"] is not None:
        parts.append(f"battery is {data['battery_percent']}%")
    return ", ".join(parts[:-1]) + f", and {parts[-1]}."
