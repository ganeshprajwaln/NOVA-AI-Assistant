from __future__ import annotations

import base64
import ctypes
import io
import json
import re
import threading
import time
from typing import Callable, List, Optional, Tuple

import requests
from PIL import Image, ImageGrab

from jarvis.config import JarvisConfig
from jarvis.tools import apps, clipboard, gui_auto, ui_control

_JSON_BLOCK_RE = re.compile(r"\{.*\}", re.DOTALL)


def _cursor_pos() -> Tuple[int, int]:
    class POINT(ctypes.Structure):
        _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]

    pt = POINT()
    ctypes.windll.user32.GetCursorPos(ctypes.byref(pt))
    return int(pt.x), int(pt.y)


def _is_failsafe_triggered() -> bool:
    x, y = _cursor_pos()
    return x <= 5 and y <= 5


def _active_window_title() -> str:
    try:
        import win32gui

        return win32gui.GetWindowText(win32gui.GetForegroundWindow()).strip()
    except Exception:
        return ""


def _capture_screen_b64() -> Tuple[str, int, int]:
    img = ImageGrab.grab()
    orig_w, orig_h = img.size
    max_w = 1440
    if img.width > max_w:
        ratio = max_w / float(img.width)
        img = img.resize((max_w, int(img.height * ratio)), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    img.convert("RGB").save(buf, format="JPEG", quality=88)
    return base64.b64encode(buf.getvalue()).decode("ascii"), orig_w, orig_h


def _parse_action_json(text: str) -> Optional[dict]:
    clean = (text or "").strip()
    m = _JSON_BLOCK_RE.search(clean)
    if not m:
        return None
    try:
        data = json.loads(m.group(0))
        return data if isinstance(data, dict) else None
    except json.JSONDecodeError:
        return None


def _ask_vision_planner(
    goal: str,
    active_title: str,
    b64_img: str,
    elements_summary: str,
    history_lines: List[str],
    config: JarvisConfig,
) -> Optional[dict]:
    model = (config.vision_model or "qwen2.5vl:3b").strip()
    hist = "\n".join(history_lines[-6:]) if history_lines else "None yet."
    system_prompt = (
        "You are NOVA, a universal autonomous Windows desktop agent that can operate ANY app on screen. "
        "Observe the screenshot, active window title, and clickable UI elements list, then output EXACTLY ONE JSON object "
        "for the single next action toward accomplishing the user's goal.\n"
        "Allowed JSON actions:\n"
        '1. {"action": "open_app", "app_name": "spotify", "reason": "..."}\n'
        '2. {"action": "focus_window", "title": "chrome", "reason": "..."}\n'
        '3. {"action": "click_element", "name": "exact element name from list", "reason": "..."}\n'
        '4. {"action": "click", "x": 500, "y": 300, "button": "left", "double": false, "reason": "..."}  (0..1000 normalized screen coordinates)\n'
        '5. {"action": "type", "text": "search text", "press_enter": true, "reason": "..."}\n'
        '6. {"action": "hotkey", "keys": "ctrl+k", "reason": "..."}\n'
        '7. {"action": "scroll", "direction": "down", "amount": 4, "reason": "..."}\n'
        '8. {"action": "wait", "seconds": 1.5, "reason": "..."}\n'
        '9. {"action": "done", "summary": "very short 1-sentence result", "reason": "..."}\n'
        "Useful app shortcuts: Ctrl+K (quick switcher in Discord/VS Code/Slack/Notion), Ctrl+L (browser URL bar), "
        "Ctrl+F (find in any app), Ctrl+Shift+M (mute in calls).\n"
        "Rules:\n"
        "- Prefer click_element whenever the target label appears in CLICKABLE UI ELEMENTS (100% exact pixel click).\n"
        "- Only use raw click coordinates if the element is missing from the list.\n"
        "- Do NOT repeat a failed step identically; try a different shortcut, scroll, or focus.\n"
        "- Safety: NEVER click Delete, Buy, Pay, Purchase, Checkout, or Send unless the user explicitly asked for it.\n"
        "- Only emit action='done' when the goal is visibly achieved on screen.\n"
        "Output JSON ONLY with no markdown or extra prose."
    )
    user_prompt = (
        f"GOAL: {goal}\n"
        f"ACTIVE WINDOW: {active_title or 'Unknown'}\n"
        f"PAST STEPS:\n{hist}\n"
        f"CLICKABLE UI ELEMENTS:\n{elements_summary}\n"
        "Choose the single best next JSON action:"
    )

    # Use stronger planner model (gemini-3.5-flash) for reliable self-correcting multi-step control!
    from jarvis.core.gemini_client import GeminiClient, resolve_gemini_key

    if (config.ai_provider or "gemini").lower() == "gemini" and resolve_gemini_key(config.gemini_api_key):
        planner_model = (config.gemini_agent_model or config.gemini_model).strip()
        try:
            gc = GeminiClient(config.gemini_api_key, planner_model)
            raw = gc.generate_vision_text(
                user_prompt,
                b64_img,
                system_prompt=system_prompt,
                temperature=0.1,
                timeout=22.0,
            )
            return _parse_action_json(raw)
        except Exception:
            if planner_model != config.gemini_model:
                gc = GeminiClient(config.gemini_api_key, config.gemini_model)
                raw = gc.generate_vision_text(
                    user_prompt,
                    b64_img,
                    system_prompt=system_prompt,
                    temperature=0.1,
                    timeout=25.0,
                )
                return _parse_action_json(raw)
            raise

    resp = requests.post(
        f"{config.ollama_host.rstrip('/')}/api/chat",
        json={
            "model": model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt, "images": [b64_img]},
            ],
            "stream": False,
            "keep_alive": "15m",
            "options": {"temperature": 0.1},
        },
        timeout=90.0,
    )
    resp.raise_for_status()
    raw = ((resp.json().get("message") or {}).get("content") or "").strip()
    return _parse_action_json(raw)


def _image_digest(b64_str: str) -> int:
    """Fast coarse frame signature to verify whether a UI action actually changed the screen."""
    return hash(b64_str[::64])


def run_ui_task(
    goal: str,
    config: JarvisConfig,
    max_steps: int = 10,
    on_progress: Optional[Callable[[str], None]] = None,
    cancel_event: Optional[threading.Event] = None,
) -> str:
    """Universal Observe -> Plan -> Act -> Verify loop for ANY desktop application."""
    task = (goal or "").strip()
    if not task:
        return "Please tell me what task to perform on screen."

    steps = max(1, min(12, int(max_steps)))
    history: List[str] = []

    for step_idx in range(1, steps + 1):
        if _is_failsafe_triggered() or (cancel_event is not None and cancel_event.is_set()):
            return "Task stopped, sir."

        if on_progress:
            on_progress(f"Step {step_idx}/{steps}: observing screen...")

        active_title = _active_window_title()
        # Never get stuck staring at NOVA's own chat window if a target app is being opened
        if "N.O.V.A." in active_title and step_idx == 1:
            ui_control._log(f"Skipping NOVA foreground window before step 1 for goal: {task!r}")

        try:
            b64, screen_w, screen_h = _capture_screen_b64()
        except Exception as exc:
            return f"Screen capture failed: {exc}"
        before_sig = _image_digest(b64)

        ui_items = ui_control.collect_ui_elements("", max_items=40)
        elem_lines = "\n".join(f"- {it['name']} ({it['type']})" for it in ui_items[:32]) or "(none)"

        try:
            action = _ask_vision_planner(task, active_title, b64, elem_lines, history, config)
        except Exception as exc:
            return f"Vision planner failed: {exc}"

        ui_control._log(f"UI step {step_idx}/{steps} active={active_title!r} elems={len(ui_items)} action={action}")

        if not action or "action" not in action:
            return "Couldn't decide the next screen step."

        kind = str(action.get("action", "")).strip().lower()
        if kind == "done":
            return str(action.get("summary") or "Task completed.")

        reason = str(action.get("reason", "")).strip()
        if on_progress:
            detail = f" — {reason[:42]}" if reason else ""
            on_progress(f"Step {step_idx}/{steps}: {kind}{detail}")

        if kind == "open_app":
            app_name = str(action.get("app_name", ""))
            res = apps.open_app(app_name, config)
            # Wait briefly for the launched app window to appear & activate
            hit = ui_control.wait_for_window(app_name, timeout=10.0)
            if hit:
                ui_control._activate_hwnd(hit[0])
                time.sleep(1.5)
            else:
                time.sleep(1.8)
        elif kind == "focus_window":
            res = ui_control.focus_window(str(action.get("title", "")))
            time.sleep(0.45)
        elif kind == "click_element":
            res = ui_control.click_ui_element(str(action.get("name", "")))
            time.sleep(0.65)
        elif kind == "click":
            nx = max(0, min(1000, int(action.get("x", 500))))
            ny = max(0, min(1000, int(action.get("y", 500))))
            px = int(nx / 1000.0 * screen_w)
            py = int(ny / 1000.0 * screen_h)
            res = gui_auto.mouse_click(
                button=str(action.get("button", "left")),
                double=bool(action.get("double", False)),
                x=px,
                y=py,
            )
            time.sleep(0.65)
        elif kind == "type":
            cur_title = _active_window_title()
            if "N.O.V.A." in cur_title:
                res = "Refused to type into NOVA's own window — focus the target app first."
            else:
                txt = str(action.get("text", ""))
                clipboard.write_clipboard(txt)
                gui_auto.press_hotkey("ctrl+v")
                if bool(action.get("press_enter", False)):
                    time.sleep(0.12)
                    gui_auto.press_hotkey("enter")
                res = f"Typed '{txt[:28]}'."
                time.sleep(0.55)
        elif kind == "hotkey":
            res = gui_auto.press_hotkey(str(action.get("keys", "")))
            time.sleep(0.55)
        elif kind == "scroll":
            res = gui_auto.scroll_screen(
                str(action.get("direction", "down")),
                int(action.get("amount", 4)),
            )
            time.sleep(0.45)
        elif kind == "wait":
            secs = max(0.3, min(4.0, float(action.get("seconds", 1.2))))
            time.sleep(secs)
            res = f"Waited {secs:.1f}s."
        else:
            res = f"Ignored unknown step '{kind}'."

        # Self-correcting verification: detect if the action produced zero visible screen change
        try:
            after_b64, _, _ = _capture_screen_b64()
            changed = (_image_digest(after_b64) != before_sig) or (_active_window_title() != active_title)
        except Exception:
            changed = True

        verdict = "screen CHANGED" if changed else "NO VISIBLE CHANGE — try a different element, shortcut, or scroll"
        target = action.get("name") or action.get("app_name") or action.get("title") or action.get("keys") or action.get("text") or ""
        history.append(f"{step_idx}. {kind}({str(target)[:28]}) -> {res} [{verdict}]")
        # Prevent infinite loop if the model repeats the exact same failing action 3 times
        if len(history) >= 3 and history[-1].split(") ->")[0].split(". ", 1)[1] == history[-2].split(") ->")[0].split(". ", 1)[1] == history[-3].split(") ->")[0].split(". ", 1)[1]:
            return f"Got stuck after repeating {kind}. Last result: {res}"

    last = history[-1].split("-> ", 1)[-1] if history else "no steps executed"
    return f"Couldn't finish all steps. Last step: {last}"
