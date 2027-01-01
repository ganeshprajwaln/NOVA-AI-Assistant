from __future__ import annotations

import ctypes
import json
import os
import re
import time
import unicodedata
from typing import Dict, List, Optional, Tuple

import psutil

from jarvis.config import DATA_DIR, JarvisConfig
from jarvis.tools import apps, clipboard, gui_auto

DISCORD_SHORTCUTS_PATH = DATA_DIR / "discord_shortcuts.json"
UI_LOG_PATH = DATA_DIR / "ui_agent.log"


def _log(msg: str) -> None:
    try:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        ts = time.strftime("%H:%M:%S")
        with open(UI_LOG_PATH, "a", encoding="utf-8") as f:
            f.write(f"[{ts}] {msg}\n")
    except Exception:
        pass


def normalize_label(text: str) -> str:
    """Normalize fancy Unicode text/emojis/brackets (e.g. '『GENERAL-』🤔' -> 'general')."""
    if not text:
        return ""
    decomposed = unicodedata.normalize("NFKD", text)
    ascii_only = decomposed.encode("ascii", "ignore").decode("ascii").lower()
    cleaned = re.sub(r"[^a-z0-9]+", " ", ascii_only).strip()
    return cleaned


def _find_window_hwnd(title_query: str) -> Optional[Tuple[int, str]]:
    """Find best visible window matching app/process name or window title."""
    q = (title_query or "").strip().lower()
    if not q:
        return None
    exact: List[Tuple[int, str]] = []
    partial: List[Tuple[int, str]] = []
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
            pname = ""
            try:
                pname = psutil.Process(pid).name().lower().removesuffix(".exe")
            except Exception:
                pass
            tl = title.lower()
            if tl == q or pname == q:
                exact.append((hwnd, title))
            elif q in tl or (pname and q in pname):
                partial.append((hwnd, title))

        win32gui.EnumWindows(_enum_cb, None)
    except Exception:
        return None
    if exact:
        return exact[0]
    if partial:
        return partial[0]
    return None


def _activate_hwnd(hwnd: int) -> None:
    import win32con
    import win32gui

    try:
        if win32gui.IsIconic(hwnd):
            win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
        else:
            win32gui.ShowWindow(hwnd, win32con.SW_SHOW)
        # Allow SetForegroundWindow reliably even from a background thread
        ctypes.windll.user32.keybd_event(0x12, 0, 0, 0)  # Alt press
        ctypes.windll.user32.keybd_event(0x12, 0, 2, 0)  # Alt release
        win32gui.SetForegroundWindow(hwnd)
    except Exception:
        pass


def focus_window(title_query: str) -> str:
    hit = _find_window_hwnd(title_query)
    if not hit:
        return f"Couldn't find '{title_query}', sir."
    hwnd, _ = hit
    _activate_hwnd(hwnd)
    return "Focused, sir."


def wait_for_window(title_query: str, timeout: float = 12.0) -> Optional[Tuple[int, str]]:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        hit = _find_window_hwnd(title_query)
        if hit:
            return hit
        time.sleep(0.5)
    return None


def _get_uia_root(window_query: str = ""):
    import uiautomation as auto

    if window_query.strip():
        hit = _find_window_hwnd(window_query)
        if hit:
            hwnd, _ = hit
            _activate_hwnd(hwnd)
            time.sleep(0.15)
            return auto.ControlFromHandle(hwnd)
    return auto.GetForegroundControl()


_INTERESTING_TYPES = {
    "ButtonControl",
    "ListItemControl",
    "TreeItemControl",
    "TabItemControl",
    "HyperlinkControl",
    "MenuItemControl",
    "EditControl",
    "CheckBoxControl",
    "ComboBoxControl",
    "RadioButtonControl",
}


def collect_ui_elements(
    window_query: str = "",
    max_items: int = 45,
    max_visited: int = 1200,
) -> List[Dict[str, object]]:
    """Extract named clickable controls and exact screen center coordinates via UI Automation."""
    import comtypes

    comtypes.CoInitialize()
    results: List[Dict[str, object]] = []
    try:
        import uiautomation as auto

        root = _get_uia_root(window_query)
        if root is None:
            return results

        queue = [(root, 0)]
        visited = 0
        seen_keys = set()
        while queue and len(results) < max_items and visited < max_visited:
            ctrl, depth = queue.pop(0)
            visited += 1
            try:
                ctype = ctrl.ControlTypeName
                name = (ctrl.Name or "").strip()
                if ctype in _INTERESTING_TYPES and name and len(name) <= 80:
                    rect = ctrl.BoundingRectangle
                    w = rect.right - rect.left
                    h = rect.bottom - rect.top
                    if w > 4 and h > 4 and rect.left >= -20 and rect.top >= -20:
                        cx = int((rect.left + rect.right) / 2)
                        cy = int((rect.top + rect.bottom) / 2)
                        key = (name.lower(), cx // 12, cy // 12)
                        if key not in seen_keys:
                            seen_keys.add(key)
                            results.append(
                                {
                                    "name": name,
                                    "type": ctype.removesuffix("Control"),
                                    "x": cx,
                                    "y": cy,
                                }
                            )
                if depth < 18:
                    for child in ctrl.GetChildren():
                        queue.append((child, depth + 1))
            except Exception:
                continue
    except Exception:
        pass
    return results


def list_ui_elements(window_query: str = "", max_items: int = 12) -> str:
    items = collect_ui_elements(window_query=window_query, max_items=max_items)
    if not items:
        return "No clickable controls found in that window."
    names = [str(i["name"])[:24] for i in items[:8]]
    return "Visible controls: " + ", ".join(names) + "."


def click_ui_element(
    target_text: str,
    window_query: str = "",
    config: Optional[JarvisConfig] = None,
) -> str:
    q_raw = (target_text or "").strip().lower()
    q_norm = normalize_label(target_text)
    if not q_raw and not q_norm:
        return "Please tell me what to click, sir."

    # Skip slow deep UIA scans on Electron/browser apps when fast Gemini Vision fallback is available
    win_low = (window_query or "").strip().lower()
    fast_cap = 360 if (config is not None and win_low in {"discord", "chrome", "msedge", "edge", "brave", "firefox"}) else 1200
    items = collect_ui_elements(window_query=window_query, max_items=160, max_visited=fast_cap)
    _log(f"click_ui_element({target_text!r}, window={window_query!r}) scanned {len(items)} items (cap={fast_cap})")

    best = None
    best_score = -1.0
    for item in items:
        name_raw = str(item["name"]).lower()
        name_norm = normalize_label(name_raw)
        if name_raw == q_raw:
            score = 120.0
        elif q_norm and name_norm == q_norm:
            score = 110.0
        elif q_norm and name_norm.startswith(q_norm):
            score = 90.0 - abs(len(name_norm) - len(q_norm)) * 0.1
        elif q_norm and f" {q_norm} " in f" {name_norm} ":
            score = 80.0 - abs(len(name_norm) - len(q_norm)) * 0.1
        elif q_norm and q_norm in name_norm:
            score = 65.0 - abs(len(name_norm) - len(q_norm)) * 0.1
        elif q_raw in name_raw:
            score = 55.0 - abs(len(name_raw) - len(q_raw)) * 0.1
        else:
            continue
        if score > best_score:
            best_score = score
            best = item

    if best is not None:
        _log(f"Clicking '{best['name']}' at ({best['x']}, {best['y']}) score={best_score:.1f}")
        gui_auto.mouse_click("left", double=False, x=int(best["x"]), y=int(best["y"]))
        return "Done, sir."

    # Automatic Gemini Vision fallback (nails YouTube thumbnails/titles, buttons, Electron & canvas apps!)
    if config is not None:
        hwnd = None
        if window_query.strip():
            hit = _find_window_hwnd(window_query)
            if hit:
                hwnd = hit[0]
        desc = (
            f"Find the clickable item, video thumbnail, video title, link, or button matching '{target_text}' "
            "visible on the screen (for example on YouTube, a browser, or an app window). "
            "Return the center of the title or thumbnail to click."
        )
        pos = _vision_click_target(desc, config, hwnd)
        if pos is not None:
            _log(f"Vision fallback click '{target_text}' at {pos}")
            gui_auto.mouse_click("left", double=False, x=pos[0], y=pos[1])
            return "Done, sir."

    return f"Couldn't find '{target_text}' on screen, sir."


_SETTINGS_PAGES: Dict[str, str] = {
    "bluetooth": "ms-settings:bluetooth",
    "bluetooth and devices": "ms-settings:bluetooth",
    "bluetooth & devices": "ms-settings:bluetooth",
    "devices": "ms-settings:bluetooth",
    "wifi": "ms-settings:network-wifi",
    "wi-fi": "ms-settings:network-wifi",
    "network": "ms-settings:network-status",
    "display": "ms-settings:display",
    "screen": "ms-settings:display",
    "sound": "ms-settings:sound",
    "audio": "ms-settings:sound",
    "apps": "ms-settings:appsfeatures",
    "installed apps": "ms-settings:appsfeatures",
    "storage": "ms-settings:storage",
    "power": "ms-settings:powersleep",
    "battery": "ms-settings:batterysaver",
    "windows update": "ms-settings:windowsupdate",
    "update": "ms-settings:windowsupdate",
    "updates": "ms-settings:windowsupdate",
    "privacy": "ms-settings:privacy",
    "microphone": "ms-settings:privacy-microphone",
    "camera": "ms-settings:privacy-webcam",
    "personalization": "ms-settings:personalization",
    "wallpaper": "ms-settings:personalization-background",
    "theme": "ms-settings:themes",
    "startup": "ms-settings:startupapps",
    "default apps": "ms-settings:defaultapps",
    "notifications": "ms-settings:notifications",
    "gaming": "ms-settings:gaming-gamebar",
}


def open_windows_setting(section: str, click_after: str = "") -> str:
    key = normalize_label(section)
    uri = _SETTINGS_PAGES.get(key)
    if not uri:
        for k, v in _SETTINGS_PAGES.items():
            if k in key or key in k:
                uri = v
                break
    if not uri:
        uri = "ms-settings:"

    os.startfile(uri)  # type: ignore[attr-defined]
    hit = wait_for_window("settings", timeout=8.0)
    if hit:
        _activate_hwnd(hit[0])
        time.sleep(1.3)
    else:
        time.sleep(1.5)

    if click_after.strip():
        res = click_ui_element(click_after, "settings", config=None)
        if res == "Done, sir." or res.startswith("Clicked"):
            return f"Opened {section.title()} settings and clicked {click_after}."
        return f"Opened {section.title()} settings, but couldn't find '{click_after}'."
    return f"Opened {section.title()} settings."


# ---------- Smart Discord Navigator ----------


def _load_discord_shortcuts() -> Dict[str, str]:
    try:
        if DISCORD_SHORTCUTS_PATH.exists():
            raw = json.loads(DISCORD_SHORTCUTS_PATH.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                return {str(k).lower().strip(): str(v).strip() for k, v in raw.items()}
    except Exception:
        pass
    return {}


def _quick_switch_discord(query: str, prefix: str = "") -> None:
    """Use Discord's native Ctrl+K Quick Switcher with prefix ('*' server, '#' text, '!' voice) to avoid Game Profiles."""
    _log(f"Discord quick switch: prefix={prefix!r} query={query!r}")
    gui_auto.press_hotkey("escape")
    time.sleep(0.10)
    gui_auto.press_hotkey("ctrl+k")
    time.sleep(0.45)
    gui_auto.press_hotkey("ctrl+a")
    time.sleep(0.05)
    gui_auto.press_hotkey("backspace")
    time.sleep(0.05)
    clipboard.write_clipboard(f"{prefix}{query.strip()}")
    gui_auto.press_hotkey("ctrl+v")
    time.sleep(0.85)
    gui_auto.press_hotkey("enter")
    time.sleep(0.65)


def _vision_click_target(
    description: str,
    config: JarvisConfig,
    window_hwnd: Optional[int] = None,
) -> Optional[Tuple[int, int]]:
    """Locate a visual UI target (handles fancy Unicode fonts & Electron apps) using Gemini Vision."""
    import base64
    import io
    from PIL import Image, ImageGrab
    from jarvis.core.gemini_client import GeminiClient, resolve_gemini_key

    if (config.ai_provider or "gemini").lower() != "gemini" or not resolve_gemini_key(config.gemini_api_key):
        return None

    try:
        if window_hwnd:
            _activate_hwnd(window_hwnd)
            time.sleep(0.25)
        img = ImageGrab.grab()
        orig_w, orig_h = img.size
        max_w = 1280
        if img.width > max_w:
            ratio = max_w / float(img.width)
            img = img.resize((max_w, int(img.height * ratio)), Image.Resampling.LANCZOS)
        buf = io.BytesIO()
        img.convert("RGB").save(buf, format="JPEG", quality=88)
        b64 = base64.b64encode(buf.getvalue()).decode("ascii")

        gc = GeminiClient(config.gemini_api_key, config.gemini_model)
        prompt = (
            f"Locate this UI element on the screen: {description}\n"
            "Return JSON ONLY with normalized coordinates in 0..1000 relative to the full image: "
            '{"found": true, "x": 120, "y": 900, "label": "exact label seen"} '
            'or {"found": false}. No markdown, no extra text.'
        )
        raw = gc.generate_vision_text(prompt, b64, temperature=0.0, timeout=25.0)
        _log(f"vision locate ({description[:45]!r}) -> {raw[:140]}")
        m = re.search(r"\{.*\}", raw, re.DOTALL)
        if not m:
            return None
        data = json.loads(m.group(0))
        if not data.get("found"):
            return None
        nx = max(0, min(1000, int(data["x"])))
        ny = max(0, min(1000, int(data["y"])))
        px = int(nx / 1000.0 * orig_w)
        py = int(ny / 1000.0 * orig_h)
        return px, py
    except Exception as exc:
        _log(f"vision locate error: {exc}")
        return None


def discord_join(
    config: JarvisConfig,
    server: str = "",
    channel: str = "",
    voice_chat: str = "",
) -> str:
    # 1. Check saved deep-link shortcut first (instant <1s!)
    shortcuts = _load_discord_shortcuts()
    for candidate in (voice_chat, channel, server):
        key = (candidate or "").strip().lower()
        if key and key in shortcuts:
            url = shortcuts[key]
            os.startfile(url)  # type: ignore[attr-defined]
            return f"Opening Discord shortcut '{candidate}'."

    # 2. Ensure Discord is running and focused
    hit = _find_window_hwnd("discord")
    if not hit:
        apps.open_app("discord", config)
        hit = wait_for_window("discord", timeout=16.0)
        if not hit:
            return "Discord didn't open in time. Please check if it's installed."
        # Extra warm-up for Electron UI to finish hydrating
        time.sleep(2.5)
    hwnd, _ = hit
    _activate_hwnd(hwnd)
    time.sleep(0.35)

    # If user didn't pass any target, just open Discord
    if not any((server.strip(), channel.strip(), voice_chat.strip())):
        return "Opened Discord."

    steps_done: List[str] = []

    # 3. Navigate to server first if specified (Quick Switcher '*' filters servers)
    if server.strip():
        _quick_switch_discord(server, prefix="*")
        steps_done.append(f"server {server}")
        time.sleep(0.35)

    # 4. Navigate to text channel if specified (Quick Switcher '#' filters text channels)
    if channel.strip() and not voice_chat.strip():
        # Try exact UI Automation click first if already inside the server
        click_res = click_ui_element(channel, "discord")
        if click_res == "Done, sir." or click_res.startswith("Clicked"):
            steps_done.append(f"channel {channel}")
        else:
            _quick_switch_discord(channel, prefix="#")
            steps_done.append(f"channel {channel}")

    # 5. Join voice channel if specified (strip filler words like "voice"/"vc"/"channel" so 'general voice' -> 'general')
    if voice_chat.strip():
        vc_clean = re.sub(
            r"\b(?:voice\s+chat|voice\s+channel|voice|vc|channel)\b",
            "",
            voice_chat,
            flags=re.IGNORECASE,
        ).strip() or voice_chat.strip()

        if channel.strip():
            ch_clean = re.sub(r"\b(?:text\s+channel|channel)\b", "", channel, flags=re.IGNORECASE).strip() or channel.strip()
            c_res = click_ui_element(ch_clean, "discord")
            if c_res != "Done, sir." and not c_res.startswith("Clicked"):
                _quick_switch_discord(ch_clean, prefix="#")
            steps_done.append(f"channel {ch_clean}")
            time.sleep(0.35)

        vc_res = click_ui_element(f"{vc_clean} (voice channel)", "discord")
        if vc_res != "Done, sir." and not vc_res.startswith("Clicked"):
            vc_res = click_ui_element(vc_clean, "discord")
        if vc_res == "Done, sir." or vc_res.startswith("Clicked"):
            steps_done.append(f"voice chat {vc_clean}")
        else:
            # First try Gemini Vision directly (reads styled Unicode names like 『GENERAL-』🤔 & speaker icons!)
            vc_desc = (
                f"In Discord's left channel sidebar, find the VOICE channel (has a speaker icon, NOT a # hash icon) "
                f"whose name matches '{vc_clean}' even if stylized with brackets or emojis."
            )
            pos = _vision_click_target(vc_desc, config, hwnd)
            if pos is not None:
                _log(f"Vision clicking Discord voice '{vc_clean}' at {pos}")
                gui_auto.mouse_click("left", double=False, x=pos[0], y=pos[1])
                steps_done.append(f"voice chat {vc_clean}")
            else:
                # Try scrolling the sidebar down once and re-checking with vision
                try:
                    import win32gui

                    left, top, right, bottom = win32gui.GetWindowRect(hwnd)
                    sb_x = left + min(180, max(80, (right - left) // 8))
                    sb_y = top + (bottom - top) // 2
                    import ctypes as _ct

                    _ct.windll.user32.SetCursorPos(sb_x, sb_y)
                    time.sleep(0.1)
                    gui_auto.scroll_screen("down", 6)
                    time.sleep(0.45)
                except Exception:
                    pass
                pos2 = _vision_click_target(vc_desc, config, hwnd)
                if pos2 is not None:
                    _log(f"Vision clicking Discord voice '{vc_clean}' (after scroll) at {pos2}")
                    gui_auto.mouse_click("left", double=False, x=pos2[0], y=pos2[1])
                    steps_done.append(f"voice chat {vc_clean}")
                else:
                    _quick_switch_discord(vc_clean, prefix="!")
                    steps_done.append(f"voice chat {vc_clean} (couldn't verify)")

    return "Opened Discord and switched to " + ", ".join(steps_done) + "."


def discord_voice_action(action: str, config: Optional[JarvisConfig] = None) -> str:
    act = (action or "").strip().lower().replace("-", "_").replace(" ", "_")
    hit = _find_window_hwnd("discord")
    if not hit:
        return "Discord isn't open, sir."
    hwnd, _ = hit
    _activate_hwnd(hwnd)
    time.sleep(0.25)

    if act in {"disconnect", "leave", "leave_voice", "leave_call", "hang_up"}:
        res = click_ui_element("Disconnect", "discord")
        if res == "Done, sir." or res.startswith("Clicked"):
            return "Disconnected from voice chat."
        if config is not None:
            desc = (
                "Inside Discord's bottom-left 'Voice Connected' panel (to the right of the vertical server icons bar, "
                "above the user avatar/mute/deafen bar), find the Disconnect button (small phone icon with an X next to it on the right side of that panel)."
            )
            pos = _vision_click_target(desc, config, hwnd)
            if pos is not None:
                _log(f"Vision clicking Discord Disconnect at {pos}")
                gui_auto.mouse_click("left", double=False, x=pos[0], y=pos[1])
                return "Disconnected from voice chat."
        return "Couldn't spot the Disconnect button, sir."

    if act in {"mute", "unmute", "toggle_mute"}:
        gui_auto.press_hotkey("ctrl+shift+m")
        return "Toggled Discord mute."

    if act in {"deafen", "undeafen", "toggle_deafen"}:
        gui_auto.press_hotkey("ctrl+shift+d")
        return "Toggled Discord deafen."

    return f"Unknown Discord action '{action}'."
