from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional, Tuple

from jarvis.config import JarvisConfig
from jarvis.tools import (
    apps,
    clipboard,
    doc_qa,
    files_web,
    google_workspace,
    gui_agent,
    gui_auto,
    jarvis_extras,
    media_apps,
    power_ops,
    system_ctrl,
    ui_control,
    vision,
)
from jarvis.tools.automations import AutomationManager
from jarvis.tools.jarvis_extras import MemoryManager
from jarvis.tools.productivity import ProductivityManager
from jarvis.tools.routines import RoutineManager
from jarvis.tools.screen_watch import ScreenWatcher
from jarvis.tools.second_brain import SecondBrain
from jarvis.tools.shortcuts import ShortcutManager


@dataclass
class ToolDefinition:
    name: str
    description: str
    parameters: Dict[str, Any]
    handler: Callable[..., str]
    requires_confirmation: Optional[Callable[[Dict[str, Any], JarvisConfig], Optional[str]]] = None

    def to_ollama_schema(self) -> Dict[str, Any]:
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.parameters,
            },
        }


class ToolRegistry:
    def __init__(self, config: JarvisConfig) -> None:
        self.config = config
        self._tools: Dict[str, ToolDefinition] = {}

    def register(self, tool: ToolDefinition) -> None:
        self._tools[tool.name] = tool

    def get(self, name: str) -> Optional[ToolDefinition]:
        return self._tools.get(name)

    def ollama_schemas(self) -> List[Dict[str, Any]]:
        return [t.to_ollama_schema() for t in self._tools.values()]

    def confirmation_message(self, name: str, args: Dict[str, Any]) -> Optional[str]:
        if not self.config.confirm_destructive_actions:
            return None
        tool = self._tools.get(name)
        if not tool or not tool.requires_confirmation:
            return None
        return tool.requires_confirmation(args, self.config)

    def execute(self, name: str, args: Dict[str, Any]) -> str:
        tool = self._tools.get(name)
        if not tool:
            return f"Unknown tool: {name}"
        try:
            return str(tool.handler(**args))
        except TypeError as exc:
            return f"Invalid arguments for {name}: {exc}"
        except Exception as exc:
            return f"Tool '{name}' failed: {exc}"

    def match_multi_step_ui(self, user_text: str) -> Optional[Tuple[str, Dict[str, Any]]]:
        """Route multi-step app requests cleanly: never hijack saving/creating/scheduling requests!"""
        raw = user_text.strip()
        low = raw.lower()

        # Never execute when the user is saving, creating, scheduling, or remembering a command/routine
        if any(kw in low for kw in ("routine", "macro", "automation", "schedule", "remind me", "remember that")):
            return None
        if low.startswith(("save ", "create ", "add ", "update ", "delete ", "remove ", "edit ", "make a routine")):
            return None

        # Instant Windows Settings deep-link + optional button click
        if "settings" in low and any(k in low for k in ("go to ", "open ", "click ")):
            m_set = re.search(
                r"go to\s+(.+?)(?:\s*(?:,|and|then)\s*click\s+(?:on\s+|the\s+)?(.+?))?$",
                low,
            )
            if m_set:
                sec = m_set.group(1).strip().strip(".,!?")
                btn = (m_set.group(2) or "").strip().strip(".,!?").removesuffix(" button").strip()
                return ("open_windows_setting", {"section": sec, "click_after": btn})

        # Smart Discord multi-step shortcut ("open Discord and then join X and then join Y")
        if "discord" in low and any(k in low for k in ("channel", "voice", "server", "join ")):
            m_disc = re.search(
                r"join\s+(?:the\s+)?(.+?)\s+(?:and\s+then\s+|then\s+|and\s+)join\s+(?:the\s+)?(.+?)(?:\s+voice(?:\s+chat|\s+channel)?)?\.?$",
                raw,
                flags=re.IGNORECASE,
            )
            if m_disc:
                srv = m_disc.group(1).strip().strip(".,!?")
                vc = m_disc.group(2).strip().strip(".,!?")
                return ("discord_join", {"server": srv, "voice_chat": vc})
            return None
        has_chain = any(sep in low for sep in (" then ", " and ", ","))
        has_open_or_nav = low.startswith(("open ", "go to ", "navigate "))
        has_ui_verb = any(
            v in low
            for v in (
                "click ",
                "press ",
                "select ",
                "turn on ",
                "turn off ",
                "toggle ",
                "join ",
                "add device",
                "sign in",
                "log in",
                "playlist",
                "search for ",
                "go to ",
                "navigate to ",
                "switch to ",
            )
        )
        # Skip simple dual commands like "set volume to 30% and open youtube"
        if "volume" in low or "brightness" in low or "screenshot" in low or "timer" in low:
            return None
        if has_chain and has_open_or_nav and has_ui_verb:
            return ("run_ui_task", {"goal": raw})
        return None

    def match_fast_path(self, user_text: str) -> Optional[Tuple[str, Dict[str, Any]]]:
        """Instant deterministic routing for simple single commands (no LLM wait)."""
        if not self.config.fast_path_enabled:
            return None
        text = user_text.strip().lower().strip(".,!?")
        # Never hijack multi-clause or conversational prompts
        if not text or any(tok in text for tok in (" and ", " then ", " after ", " also ", " because ", "?")):
            return None

        exact_map: Dict[str, Tuple[str, Dict[str, Any]]] = {
            "lock": ("system_action", {"action": "lock"}),
            "lock pc": ("system_action", {"action": "lock"}),
            "lock my pc": ("system_action", {"action": "lock"}),
            "lock screen": ("system_action", {"action": "lock"}),
            "lock computer": ("system_action", {"action": "lock"}),
            "sleep": ("system_action", {"action": "sleep"}),
            "sleep pc": ("system_action", {"action": "sleep"}),
            "show desktop": ("system_action", {"action": "show_desktop"}),
            "minimize all": ("system_action", {"action": "show_desktop"}),
            "empty recycle bin": ("system_action", {"action": "empty_recycle_bin"}),
            "empty the recycle bin": ("system_action", {"action": "empty_recycle_bin"}),
            "clear recycle bin": ("system_action", {"action": "empty_recycle_bin"}),
            "clear the recycle bin": ("system_action", {"action": "empty_recycle_bin"}),
            "cancel shutdown": ("system_action", {"action": "cancel_shutdown"}),
            "abort shutdown": ("system_action", {"action": "cancel_shutdown"}),
            "cancel restart": ("system_action", {"action": "cancel_shutdown"}),
            "mute": ("set_mute", {"muted": True}),
            "mute audio": ("set_mute", {"muted": True}),
            "mute volume": ("set_mute", {"muted": True}),
            "unmute": ("set_mute", {"muted": False}),
            "unmute audio": ("set_mute", {"muted": False}),
            "unmute volume": ("set_mute", {"muted": False}),
            "volume up": ("adjust_volume", {"delta": 10}),
            "turn up volume": ("adjust_volume", {"delta": 10}),
            "louder": ("adjust_volume", {"delta": 10}),
            "volume down": ("adjust_volume", {"delta": -10}),
            "turn down volume": ("adjust_volume", {"delta": -10}),
            "quieter": ("adjust_volume", {"delta": -10}),
            "brightness up": ("adjust_brightness", {"delta": 10}),
            "brightness down": ("adjust_brightness", {"delta": -10}),
            "take screenshot": ("take_screenshot", {}),
            "take a screenshot": ("take_screenshot", {}),
            "screenshot": ("take_screenshot", {}),
            "pause": ("media_control", {"action": "play_pause"}),
            "pause music": ("media_control", {"action": "play_pause"}),
            "resume music": ("media_control", {"action": "play_pause"}),
            "play music": ("media_control", {"action": "play_pause"}),
            "next track": ("media_control", {"action": "next"}),
            "next song": ("media_control", {"action": "next"}),
            "skip song": ("media_control", {"action": "next"}),
            "previous track": ("media_control", {"action": "previous"}),
            "previous song": ("media_control", {"action": "previous"}),
            "system status": ("get_system_status", {}),
            "pc status": ("get_system_status", {}),
            "running apps": ("list_running_apps", {}),
            "list running apps": ("list_running_apps", {}),
        }
        if text in exact_map:
            return exact_map[text]

        m = re.fullmatch(r"(?:set\s+)?volume\s+(?:to\s+)?(\d{1,3})%?", text)
        if m:
            return ("set_volume", {"level": int(m.group(1))})

        m = re.fullmatch(r"(?:set\s+)?brightness\s+(?:to\s+)?(\d{1,3})%?", text)
        if m:
            return ("set_brightness", {"level": int(m.group(1))})

        if text in {"close tab", "close this tab"}:
            return ("window_action", {"action": "close_tab"})
        if text in {"new tab", "open new tab"}:
            return ("window_action", {"action": "new_tab"})

        m = re.fullmatch(
            r"(?:create|make)\s+(?:a\s+)?(?:new\s+)?folder\s+(?:named\s+|called\s+)?(.+?)\s+(?:on|in)\s+(?:my\s+|the\s+)?(desktop|downloads|documents|pictures|music|videos)",
            text,
        )
        if m:
            fname = m.group(1).strip().strip('"').strip("'")
            where = m.group(2).strip()
            return ("manage_file", {"action": "create_folder", "source": f"{where}/{fname}"})

        m = re.fullmatch(
            r"list\s+(?:files\s+in\s+|my\s+)?(desktop|downloads|documents|pictures|music|videos)",
            text,
        )
        if m:
            return ("manage_file", {"action": "list", "source": m.group(1).strip()})

        m = re.fullmatch(r"search\s+(youtube|google|github|wikipedia)\s+(?:for\s+)?(.+)", text)
        if m:
            return ("search_web", {"site": m.group(1).strip(), "query": m.group(2).strip()})

        if text in {"search youtube", "open youtube"}:
            return ("open_url", {"url_or_name": "youtube"})

        m = re.fullmatch(r"open\s+(.+?)\s+(?:on|in)\s+(?:chrome|google chrome|edge|firefox|brave|browser)", text)
        if m:
            site = m.group(1).strip()
            return ("open_url", {"url_or_name": site})

        m = re.fullmatch(r"open\s+(.+)", text)
        if m:
            target = m.group(1).strip()
            if target in {"desktop", "downloads", "documents", "pictures", "music", "videos", "screenshots", "home"}:
                return ("open_file_or_folder", {"path_or_query": target})
            if target in {k.lower() for k in self.config.url_shortcuts} or (
                "." in target and " " not in target and not target.endswith(".exe")
            ):
                return ("open_url", {"url_or_name": target})
            return ("open_app", {"app_name": target})

        m = re.fullmatch(r"(?:close|quit|exit)\s+(.+)", text)
        if m:
            target = m.group(1).strip()
            if target and target not in {"this", "it", "everything", "all"}:
                return ("close_app", {"app_name": target})

        if text in {"show the desktop", "go to desktop", "minimize all windows"}:
            return ("system_action", {"action": "show_desktop"})

        # Phase 1 fast-paths
        if text in {"read clipboard", "whats in my clipboard", "what's in my clipboard", "check clipboard", "show clipboard"}:
            return ("read_clipboard", {})
        if text in {"list notes", "show notes", "my notes", "read notes"}:
            return ("list_notes", {})
        if text in {"list timers", "show timers", "active timers", "my timers", "list reminders", "show reminders"}:
            return ("list_timers", {})
        if text in {"list audio apps", "audio apps", "mixer"}:
            return ("list_audio_apps", {})

        if text in {"overlay on", "enable overlay", "show overlay", "hud mode", "hud on", "turn on overlay"}:
            return ("toggle_overlay", {"enabled": True})
        if text in {"overlay off", "disable overlay", "hide overlay", "hud off", "turn off overlay"}:
            return ("toggle_overlay", {"enabled": False})
        if text in {"brief me", "morning briefing", "daily briefing", "status report", "full report"}:
            return ("morning_briefing", {})
        if text in {"weather", "whats the weather", "what's the weather", "weather today"}:
            return ("get_weather", {})
        if text in {"what do you remember", "list memories", "show memories", "my memories"}:
            return ("recall_memories", {})
        if text in {"list automations", "show automations", "my automations", "scheduled tasks"}:
            return ("list_automations", {})
        if text in {"list shortcuts", "show shortcuts", "my shortcuts"}:
            return ("list_shortcuts", {})
        if text in {"stop watching", "stop screen watch", "cancel screen watch"}:
            return ("stop_screen_watch", {})
        if text in {"check email", "check emails", "read email", "read emails", "any emails", "unread emails"}:
            return ("check_emails", {})
        if text in {"calendar", "upcoming events", "my calendar", "whats on my calendar", "what's on my calendar"}:
            return ("get_upcoming_events", {})
        if text in {"brain status", "second brain status"}:
            return ("brain_status", {})
        m = re.fullmatch(r"(?:search\s+(?:my\s+)?brain\s+for|what\s+did\s+i\s+write\s+about)\s+(.+)", text)
        if m:
            return ("ask_brain", {"query": m.group(1).strip()})
        m = re.fullmatch(r"index\s+(?:my\s+)?(.+?)(?:\s+folder)?", text)
        if m and m.group(1).strip():
            return ("index_folder", {"path_or_alias": m.group(1).strip()})
        m = re.fullmatch(r"weather\s+(?:in|for|at)\s+(.+)", text)
        if m:
            return ("get_weather", {"city": m.group(1).strip()})
        m = re.fullmatch(r"remember\s+(?:that\s+)?(.+)", text)
        if m:
            return ("remember_fact", {"fact": m.group(1).strip()})
        m = re.fullmatch(r"forget\s+(?:about\s+)?(.+)", text)
        if m:
            return ("forget_memory", {"query": m.group(1).strip()})

        # Phase 3 fast-paths
        if text in {"list routines", "show routines", "my routines"}:
            return ("list_routines", {})
        # Dynamic saved routine matching (works for ANY custom routine like "game mode", "movie mode", etc.)
        rm_ref = getattr(self, "routines", None)
        if rm_ref is not None and rm_ref.has_routine(text):
            return ("run_routine", {"name": text})
        if text in {"gaming mode", "game mode", "work mode", "study mode", "chill mode"}:
            return ("run_routine", {"name": text})
        m = re.fullmatch(r"(?:run|start|activate)\s+(?:the\s+)?(.+?)\s+routine", text)
        if m:
            return ("run_routine", {"name": m.group(1).strip()})
        m = re.fullmatch(r"(?:activate|start|enable)\s+(.+\s+mode)", text)
        if m:
            return ("run_routine", {"name": m.group(1).strip()})

        if text in {
            "leave voice chat",
            "leave voice",
            "disconnect discord",
            "leave discord call",
            "hang up discord",
            "disconnect",
            "disconnect from voice",
            "disconnect from voice chat",
            "leave the call",
            "leave call",
            "hang up",
        }:
            return ("discord_voice_action", {"action": "disconnect"})
        if text in {"deafen discord", "undeafen discord"}:
            return ("discord_voice_action", {"action": "deafen"})

        m = re.fullmatch(r"join\s+(?:the\s+)?(.+?)\s+voice(?:\s+chat|\s+channel)?", text)
        if m:
            return ("discord_join", {"voice_chat": m.group(1).strip()})

        m = re.fullmatch(r"(?:focus|switch\s+to)\s+(.+)", text)
        if m:
            return ("focus_window", {"title_query": m.group(1).strip()})

        m = re.fullmatch(r"click\s+(?:on\s+)?(?:the\s+)?(.+?)(?:\s+button)?", text)
        if m and m.group(1).strip():
            return ("click_ui_element", {"target_text": m.group(1).strip()})

        # Phase 2 fast-paths
        if text in {"scroll down", "page down"}:
            return ("scroll_screen", {"direction": "down", "amount": 5})
        if text in {"scroll up", "page up"}:
            return ("scroll_screen", {"direction": "up", "amount": 5})
        if text in {"snap left", "snap window left"}:
            return ("window_action", {"action": "snap_left"})
        if text in {"snap right", "snap window right"}:
            return ("window_action", {"action": "snap_right"})
        if text in {"maximize window", "maximize"}:
            return ("window_action", {"action": "maximize"})
        if text in {"minimize window"}:
            return ("window_action", {"action": "minimize"})
        if text in {"switch window", "next window", "alt tab"}:
            return ("window_action", {"action": "switch"})
        if text in {"top processes", "highest ram", "whats using ram", "what's using ram"}:
            return ("list_top_processes", {"sort_by": "ram"})
        if text in {"highest cpu", "whats using cpu", "what's using cpu"}:
            return ("list_top_processes", {"sort_by": "cpu"})
        if text in {
            "whats on my screen",
            "what's on my screen",
            "describe my screen",
            "look at my screen",
            "read my screen",
        }:
            return ("inspect_screen", {"question": "Briefly describe what is currently on my screen."})

        m = re.fullmatch(r"play\s+(.+?)\s+on\s+youtube", text)
        if m:
            return ("play_youtube", {"query": m.group(1).strip()})

        m = re.fullmatch(
            r"set\s+(?:a\s+)?timer\s+(?:for\s+)?(.+?)(?:\s+(?:named|called|for)\s+(.+))?",
            text,
        )
        if m and re.search(r"\d", m.group(1)):
            dur = m.group(1).strip()
            return ("set_timer", {"duration": dur, "label": (m.group(2) or "Timer").strip()})

        m = re.fullmatch(r"remind\s+me\s+(in\s+.+?)\s+to\s+(.+)", text)
        if m:
            return ("set_reminder", {"when": m.group(1).strip(), "message": m.group(2).strip()})

        m = re.fullmatch(r"remind\s+me\s+to\s+(.+?)\s+(in\s+.+|at\s+.+)", text)
        if m:
            return ("set_reminder", {"message": m.group(1).strip(), "when": m.group(2).strip()})

        m = re.fullmatch(r"(?:save|take|add)\s+(?:a\s+)?note(?::|\s+that)?\s+(.+)", text)
        if m:
            return ("save_note", {"text": m.group(1).strip()})

        m = re.fullmatch(r"set\s+([a-zA-Z0-9 ]+?)\s+volume\s+(?:to\s+)?(\d{1,3})%?", text)
        if m and m.group(1).strip() not in {"system", "master", "the", "my"}:
            return ("set_app_volume", {"app_name": m.group(1).strip(), "level": int(m.group(2))})

        m = re.fullmatch(r"(mute|unmute)\s+([a-zA-Z0-9 ]+)", text)
        if m and m.group(2).strip() not in {"audio", "volume", "sound", "pc", "system"}:
            return ("mute_app", {"app_name": m.group(2).strip(), "muted": m.group(1) == "mute"})

        return None


def _confirm_system_action(args: Dict[str, Any], cfg: JarvisConfig) -> Optional[str]:
    act = str(args.get("action", "")).strip().lower().replace("-", "_").replace(" ", "_")
    if act in set(cfg.destructive_actions):
        t = cfg.user_title
        prompts = {
            "empty_recycle_bin": f"Shall I empty the Recycle Bin, {t}?",
            "shutdown": f"Shall I shut down the system, {t}?",
            "restart": f"Shall I restart the system, {t}?",
        }
        return prompts.get(act, f"Shall I {act.replace('_', ' ')}, {t}?")
    return None


def _confirm_close_app(args: Dict[str, Any], cfg: JarvisConfig) -> Optional[str]:
    if "close_app" in set(cfg.destructive_actions):
        name = str(args.get("app_name", "the app")).strip()
        return f"Shall I close {name}, {cfg.user_title}?"
    return None


def _confirm_shell(args: Dict[str, Any], cfg: JarvisConfig) -> Optional[str]:
    return f"Shall I run that PowerShell command, {cfg.user_title}?"


def _confirm_kill(args: Dict[str, Any], cfg: JarvisConfig) -> Optional[str]:
    return f"Shall I terminate {args.get('pid_or_name', 'that process')}, {cfg.user_title}?"


def _confirm_manage_file(args: Dict[str, Any], cfg: JarvisConfig) -> Optional[str]:
    act = str(args.get("action", "")).strip().lower()
    if act == "delete":
        src = str(args.get("source", "")).strip().replace("\\", "/").split("/")[-1]
        return f"Shall I delete {src}, {cfg.user_title}?"
    return None


def build_default_registry(
    config: JarvisConfig,
    productivity: Optional[ProductivityManager] = None,
    routines: Optional[RoutineManager] = None,
    memories: Optional[MemoryManager] = None,
    automations: Optional[AutomationManager] = None,
    shortcuts: Optional[ShortcutManager] = None,
    screen_watcher: Optional[ScreenWatcher] = None,
    second_brain: Optional[SecondBrain] = None,
    on_progress: Optional[Callable[[str], None]] = None,
    on_overlay_toggle: Optional[Callable[[bool], None]] = None,
    cancel_event: Optional[Any] = None,
) -> ToolRegistry:
    reg = ToolRegistry(config)
    pm = productivity or ProductivityManager()
    rm = routines or RoutineManager()
    mm = memories or MemoryManager()
    am = automations or AutomationManager()
    sm = shortcuts or ShortcutManager()
    sw = screen_watcher or ScreenWatcher(config)
    sb = second_brain or SecondBrain()
    reg.routines = rm  # type: ignore[attr-defined]

    def _toggle_overlay(enabled: bool) -> str:
        if on_overlay_toggle:
            on_overlay_toggle(bool(enabled))
        return "HUD overlay engaged, sir." if enabled else "HUD overlay dismissed."

    def _run_routine_step(step_text: str) -> str:
        clean = step_text.strip()
        fast = reg.match_fast_path(clean) or reg.match_multi_step_ui(clean)
        if fast is not None and fast[0] != "run_routine":
            return reg.execute(fast[0], fast[1])
        # Support bare Discord join steps like "join My Server then join General voice chat"
        low = clean.lower()
        m_disc = re.search(
            r"join\s+(?:the\s+)?(.+?)\s+(?:and\s+then\s+|then\s+|and\s+)join\s+(?:the\s+)?(.+?)(?:\s+voice(?:\s+chat|\s+channel)?)?\.?$",
            clean,
            flags=re.IGNORECASE,
        )
        if m_disc:
            return reg.execute(
                "discord_join",
                {"server": m_disc.group(1).strip().strip(".,!?"), "voice_chat": m_disc.group(2).strip().strip(".,!?")},
            )
        if low.startswith("open "):
            return reg.execute("open_app", {"app_name": clean[5:].strip().strip(".,!?")})
        return f"Skipped unknown step: {step_text}"

    reg.register(
        ToolDefinition(
            name="open_app",
            description="Open a Windows application by name (e.g. Chrome, VS Code, Notepad, Calculator, Settings, Spotify, Discord, Terminal, File Explorer).",
            parameters={
                "type": "object",
                "properties": {
                    "app_name": {"type": "string", "description": "Name of the app to launch."}
                },
                "required": ["app_name"],
            },
            handler=lambda app_name: apps.open_app(app_name, config),
        )
    )

    reg.register(
        ToolDefinition(
            name="close_app",
            description="Close or terminate a running user application by name.",
            parameters={
                "type": "object",
                "properties": {
                    "app_name": {"type": "string", "description": "Name of the application to close."}
                },
                "required": ["app_name"],
            },
            handler=lambda app_name: apps.close_app(app_name, config),
            requires_confirmation=_confirm_close_app,
        )
    )

    reg.register(
        ToolDefinition(
            name="list_running_apps",
            description="List currently open user-visible applications on the PC.",
            parameters={"type": "object", "properties": {}},
            handler=apps.list_running_apps,
        )
    )

    reg.register(
        ToolDefinition(
            name="open_file_or_folder",
            description="Open a file or folder by path, known folder alias (desktop, downloads, documents, pictures, music, videos, screenshots), or filename search.",
            parameters={
                "type": "object",
                "properties": {
                    "path_or_query": {"type": "string", "description": "Path, folder alias, or filename to search and open."}
                },
                "required": ["path_or_query"],
            },
            handler=files_web.open_file_or_folder,
        )
    )

    reg.register(
        ToolDefinition(
            name="open_url",
            description="Open a website or URL shortcut (e.g. youtube, github, gmail, reddit, maps, or https://example.com) in the default browser.",
            parameters={
                "type": "object",
                "properties": {
                    "url_or_name": {"type": "string", "description": "Website name or full URL."}
                },
                "required": ["url_or_name"],
            },
            handler=lambda url_or_name: files_web.open_url(url_or_name, config),
        )
    )

    reg.register(
        ToolDefinition(
            name="search_web",
            description="Search the web in the default browser.",
            parameters={
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Search query text."},
                    "site": {
                        "type": "string",
                        "enum": ["google", "youtube", "github", "wikipedia"],
                        "description": "Site to search (default google).",
                    },
                },
                "required": ["query"],
            },
            handler=lambda query, site="google": files_web.search_web(query, site),
        )
    )

    reg.register(
        ToolDefinition(
            name="get_volume",
            description="Get the current system speaker volume and mute status.",
            parameters={"type": "object", "properties": {}},
            handler=system_ctrl.get_volume,
        )
    )

    reg.register(
        ToolDefinition(
            name="set_volume",
            description="Set the system speaker volume to a percentage from 0 to 100.",
            parameters={
                "type": "object",
                "properties": {
                    "level": {"type": "integer", "description": "Volume percentage (0-100)."}
                },
                "required": ["level"],
            },
            handler=system_ctrl.set_volume,
        )
    )

    reg.register(
        ToolDefinition(
            name="adjust_volume",
            description="Increase or decrease system volume by a relative delta (e.g. 10 or -15).",
            parameters={
                "type": "object",
                "properties": {
                    "delta": {"type": "integer", "description": "Amount to change volume by (negative lowers it)."}
                },
                "required": ["delta"],
            },
            handler=system_ctrl.adjust_volume,
        )
    )

    reg.register(
        ToolDefinition(
            name="set_mute",
            description="Mute or unmute system audio.",
            parameters={
                "type": "object",
                "properties": {
                    "muted": {"type": "boolean", "description": "True to mute, False to unmute."}
                },
                "required": ["muted"],
            },
            handler=system_ctrl.set_mute,
        )
    )

    reg.register(
        ToolDefinition(
            name="media_control",
            description="Control currently playing media (play_pause, next, previous, stop).",
            parameters={
                "type": "object",
                "properties": {
                    "action": {
                        "type": "string",
                        "enum": ["play_pause", "next", "previous", "stop"],
                        "description": "Media playback command.",
                    }
                },
                "required": ["action"],
            },
            handler=system_ctrl.media_control,
        )
    )

    reg.register(
        ToolDefinition(
            name="get_brightness",
            description="Get current screen brightness percentage.",
            parameters={"type": "object", "properties": {}},
            handler=system_ctrl.get_brightness,
        )
    )

    reg.register(
        ToolDefinition(
            name="set_brightness",
            description="Set screen brightness percentage (0-100).",
            parameters={
                "type": "object",
                "properties": {
                    "level": {"type": "integer", "description": "Brightness percentage (0-100)."}
                },
                "required": ["level"],
            },
            handler=system_ctrl.set_brightness,
        )
    )

    reg.register(
        ToolDefinition(
            name="adjust_brightness",
            description="Increase or decrease screen brightness by a relative delta (e.g. 10 or -10).",
            parameters={
                "type": "object",
                "properties": {
                    "delta": {"type": "integer", "description": "Relative brightness change."}
                },
                "required": ["delta"],
            },
            handler=system_ctrl.adjust_brightness,
        )
    )

    reg.register(
        ToolDefinition(
            name="take_screenshot",
            description="Capture a screenshot of the screen and save it to Pictures/Nova Screenshots.",
            parameters={
                "type": "object",
                "properties": {
                    "name": {"type": "string", "description": "Optional filename label."},
                    "open_after": {"type": "boolean", "description": "Open the screenshot after saving."},
                },
            },
            handler=lambda name="", open_after=False: system_ctrl.take_screenshot(name, open_after),
        )
    )

    reg.register(
        ToolDefinition(
            name="system_action",
            description="Perform a Windows system action: lock, sleep, show_desktop, minimize_windows, empty_recycle_bin, shutdown, restart, cancel_shutdown.",
            parameters={
                "type": "object",
                "properties": {
                    "action": {
                        "type": "string",
                        "enum": [
                            "lock",
                            "sleep",
                            "show_desktop",
                            "minimize_windows",
                            "empty_recycle_bin",
                            "shutdown",
                            "restart",
                            "cancel_shutdown",
                        ],
                        "description": "System action to execute.",
                    }
                },
                "required": ["action"],
            },
            handler=system_ctrl.system_action,
            requires_confirmation=_confirm_system_action,
        )
    )

    reg.register(
        ToolDefinition(
            name="get_system_status",
            description="Get live PC stats including CPU usage, RAM usage, free disk space, battery, volume, and uptime.",
            parameters={"type": "object", "properties": {}},
            handler=system_ctrl.get_system_status,
        )
    )

    # ---------- Phase 1: Timers, Reminders & Notes ----------
    reg.register(
        ToolDefinition(
            name="set_timer",
            description="Start a countdown timer (e.g. duration '5 minutes', '90 seconds', '1 hour 10 min').",
            parameters={
                "type": "object",
                "properties": {
                    "duration": {"type": "string", "description": "Duration like '5 minutes' or '30 seconds'."},
                    "label": {"type": "string", "description": "Optional timer label."},
                },
                "required": ["duration"],
            },
            handler=lambda duration, label="Timer": pm.set_timer(duration, label),
        )
    )

    reg.register(
        ToolDefinition(
            name="set_reminder",
            description="Schedule a reminder for a relative time ('in 30 minutes') or clock time ('at 5:30 pm').",
            parameters={
                "type": "object",
                "properties": {
                    "message": {"type": "string", "description": "What to remind the user about."},
                    "when": {"type": "string", "description": "When to remind (e.g. 'in 20 minutes' or 'at 6 pm')."},
                },
                "required": ["message", "when"],
            },
            handler=lambda message, when: pm.set_reminder(message, when),
        )
    )

    reg.register(
        ToolDefinition(
            name="list_timers",
            description="List all active timers and scheduled reminders.",
            parameters={"type": "object", "properties": {}},
            handler=pm.list_timers,
        )
    )

    reg.register(
        ToolDefinition(
            name="cancel_timer",
            description="Cancel an active timer or reminder by label, id, or 'all'.",
            parameters={
                "type": "object",
                "properties": {
                    "label_or_id": {"type": "string", "description": "Timer/reminder name, id, or 'all'."}
                },
                "required": ["label_or_id"],
            },
            handler=pm.cancel_timer,
        )
    )

    reg.register(
        ToolDefinition(
            name="save_note",
            description="Save a persistent note to disk.",
            parameters={
                "type": "object",
                "properties": {
                    "text": {"type": "string", "description": "Content of the note."},
                    "title": {"type": "string", "description": "Optional short title."},
                },
                "required": ["text"],
            },
            handler=lambda text, title="": pm.save_note(text, title),
        )
    )

    reg.register(
        ToolDefinition(
            name="list_notes",
            description="List saved notes.",
            parameters={"type": "object", "properties": {}},
            handler=pm.list_notes,
        )
    )

    reg.register(
        ToolDefinition(
            name="delete_note",
            description="Delete a saved note by id, keyword, or 'all'.",
            parameters={
                "type": "object",
                "properties": {
                    "query_or_id": {"type": "string", "description": "Note id, keyword, or 'all'."}
                },
                "required": ["query_or_id"],
            },
            handler=pm.delete_note,
        )
    )

    # ---------- Phase 1: Clipboard & Typing ----------
    reg.register(
        ToolDefinition(
            name="read_clipboard",
            description="Read the current text stored in the Windows clipboard.",
            parameters={"type": "object", "properties": {}},
            handler=clipboard.read_clipboard,
        )
    )

    reg.register(
        ToolDefinition(
            name="write_clipboard",
            description="Copy text to the Windows clipboard.",
            parameters={
                "type": "object",
                "properties": {
                    "text": {"type": "string", "description": "Text to copy."}
                },
                "required": ["text"],
            },
            handler=clipboard.write_clipboard,
        )
    )

    reg.register(
        ToolDefinition(
            name="type_text",
            description="Type text directly into the currently focused window.",
            parameters={
                "type": "object",
                "properties": {
                    "text": {"type": "string", "description": "Text to type."}
                },
                "required": ["text"],
            },
            handler=clipboard.type_text,
        )
    )

    # ---------- Phase 1: Per-App Audio & YouTube Auto-Play ----------
    reg.register(
        ToolDefinition(
            name="list_audio_apps",
            description="List apps currently in the Windows volume mixer and their volume/mute state.",
            parameters={"type": "object", "properties": {}},
            handler=media_apps.list_audio_apps,
        )
    )

    reg.register(
        ToolDefinition(
            name="set_app_volume",
            description="Set the audio volume (0-100) for a specific running app (e.g. Chrome, Discord, Spotify, Edge).",
            parameters={
                "type": "object",
                "properties": {
                    "app_name": {"type": "string", "description": "App name."},
                    "level": {"type": "integer", "description": "Volume percentage (0-100)."},
                },
                "required": ["app_name", "level"],
            },
            handler=media_apps.set_app_volume,
        )
    )

    reg.register(
        ToolDefinition(
            name="mute_app",
            description="Mute or unmute a specific running app in the Windows volume mixer.",
            parameters={
                "type": "object",
                "properties": {
                    "app_name": {"type": "string", "description": "App name."},
                    "muted": {"type": "boolean", "description": "True to mute, False to unmute."},
                },
                "required": ["app_name", "muted"],
            },
            handler=media_apps.mute_app,
        )
    )

    reg.register(
        ToolDefinition(
            name="play_youtube",
            description="Find the top matching YouTube video and open it directly to auto-play.",
            parameters={
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Song or video name to play."}
                },
                "required": ["query"],
            },
            handler=media_apps.play_youtube,
        )
    )

    # ---------- Phase 2: Safe Shell, File Ops & Process Inspector ----------
    reg.register(
        ToolDefinition(
            name="run_shell_command",
            description="Run a Windows PowerShell command (always asks user permission first).",
            parameters={
                "type": "object",
                "properties": {
                    "command": {"type": "string", "description": "PowerShell command to run."},
                    "timeout": {"type": "integer", "description": "Timeout in seconds (default 20)."},
                },
                "required": ["command"],
            },
            handler=lambda command, timeout=20: power_ops.run_shell_command(command, timeout),
            requires_confirmation=_confirm_shell,
        )
    )

    reg.register(
        ToolDefinition(
            name="manage_file",
            description="List, create_folder, create_file, rename, move, copy, zip, unzip, or delete files/folders (supports aliases like desktop, downloads, documents).",
            parameters={
                "type": "object",
                "properties": {
                    "action": {
                        "type": "string",
                        "enum": [
                            "list",
                            "create_folder",
                            "create_file",
                            "rename",
                            "move",
                            "copy",
                            "zip",
                            "unzip",
                            "delete",
                        ],
                    },
                    "source": {"type": "string", "description": "Source file or folder path (or alias like downloads/foo.zip)."},
                    "destination": {"type": "string", "description": "Destination path or new name (if applicable)."},
                    "content": {"type": "string", "description": "Text content for create_file."},
                },
                "required": ["action", "source"],
            },
            handler=lambda action, source, destination="", content="": power_ops.manage_file(
                action, source, destination, content
            ),
            requires_confirmation=_confirm_manage_file,
        )
    )

    reg.register(
        ToolDefinition(
            name="list_top_processes",
            description="Show the top CPU or RAM consuming running processes.",
            parameters={
                "type": "object",
                "properties": {
                    "sort_by": {"type": "string", "enum": ["ram", "cpu"]},
                    "limit": {"type": "integer"},
                },
            },
            handler=lambda sort_by="ram", limit=3: power_ops.list_top_processes(sort_by, limit),
        )
    )

    reg.register(
        ToolDefinition(
            name="kill_process",
            description="Terminate a running process by PID or name (asks user permission first).",
            parameters={
                "type": "object",
                "properties": {
                    "pid_or_name": {"type": "string", "description": "Process PID or name."}
                },
                "required": ["pid_or_name"],
            },
            handler=power_ops.kill_process,
            requires_confirmation=_confirm_kill,
        )
    )

    # ---------- Phase 2: Mouse, Keyboard & Window Automation ----------
    reg.register(
        ToolDefinition(
            name="press_hotkey",
            description="Press a keyboard key or shortcut combination (e.g. ctrl+c, ctrl+t, alt+tab, win+left, enter, escape).",
            parameters={
                "type": "object",
                "properties": {
                    "keys": {"type": "string", "description": "Key or hotkey combination."}
                },
                "required": ["keys"],
            },
            handler=gui_auto.press_hotkey,
        )
    )

    reg.register(
        ToolDefinition(
            name="scroll_screen",
            description="Scroll the mouse wheel up or down.",
            parameters={
                "type": "object",
                "properties": {
                    "direction": {"type": "string", "enum": ["up", "down"]},
                    "amount": {"type": "integer", "description": "Number of scroll steps (1-20)."},
                },
            },
            handler=lambda direction="down", amount=4: gui_auto.scroll_screen(direction, amount),
        )
    )

    reg.register(
        ToolDefinition(
            name="mouse_click",
            description="Click the mouse (optionally at x, y screen coordinates).",
            parameters={
                "type": "object",
                "properties": {
                    "button": {"type": "string", "enum": ["left", "right", "middle"]},
                    "double": {"type": "boolean"},
                    "x": {"type": "integer"},
                    "y": {"type": "integer"},
                },
            },
            handler=lambda button="left", double=False, x=None, y=None: gui_auto.mouse_click(
                button, double, x, y
            ),
        )
    )

    reg.register(
        ToolDefinition(
            name="window_action",
            description="Window/browser shortcut action: switch, snap_left, snap_right, maximize, minimize, new_tab, close_tab, next_tab, prev_tab, refresh, zoom_in, zoom_out, copy, paste, undo, select_all.",
            parameters={
                "type": "object",
                "properties": {
                    "action": {
                        "type": "string",
                        "enum": [
                            "switch",
                            "snap_left",
                            "snap_right",
                            "maximize",
                            "minimize",
                            "new_tab",
                            "close_tab",
                            "next_tab",
                            "prev_tab",
                            "refresh",
                            "zoom_in",
                            "zoom_out",
                            "copy",
                            "paste",
                            "undo",
                            "select_all",
                        ],
                    }
                },
                "required": ["action"],
            },
            handler=gui_auto.window_action,
        )
    )

    # ---------- Phase 2: Local Ollama Screen Vision ----------
    reg.register(
        ToolDefinition(
            name="inspect_screen",
            description="Capture the current screen and analyze what is visible (errors, text, active UI) using the local Ollama vision model.",
            parameters={
                "type": "object",
                "properties": {
                    "question": {"type": "string", "description": "What to look for or answer about the screen."}
                },
            },
            handler=lambda question="Briefly describe what is currently visible on my screen.": vision.inspect_screen(
                question, config
            ),
        )
    )

    # ---------- Phase 3: Custom Routines ----------
    reg.register(
        ToolDefinition(
            name="run_routine",
            description="Run a saved multi-step routine such as 'gaming mode', 'work mode', 'study mode', or 'chill mode'.",
            parameters={
                "type": "object",
                "properties": {
                    "name": {"type": "string", "description": "Routine name (e.g. 'gaming mode')."}
                },
                "required": ["name"],
            },
            handler=lambda name: rm.run_routine(name, _run_routine_step),
        )
    )

    reg.register(
        ToolDefinition(
            name="list_routines",
            description="List all saved custom routines.",
            parameters={"type": "object", "properties": {}},
            handler=rm.list_routines,
        )
    )

    reg.register(
        ToolDefinition(
            name="create_routine",
            description="Create or update a custom routine with a list of commands to run sequentially.",
            parameters={
                "type": "object",
                "properties": {
                    "name": {"type": "string", "description": "Routine name (e.g. 'movie mode')."},
                    "commands": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Ordered list of commands to run.",
                    },
                },
                "required": ["name", "commands"],
            },
            handler=lambda name, commands: rm.create_routine(name, commands),
        )
    )

    reg.register(
        ToolDefinition(
            name="delete_routine",
            description="Delete a saved routine by name.",
            parameters={
                "type": "object",
                "properties": {
                    "name": {"type": "string", "description": "Routine name to delete."}
                },
                "required": ["name"],
            },
            handler=rm.delete_routine,
        )
    )

    # ---------- Phase 4: Autonomous UI Control & Discord Navigation ----------
    reg.register(
        ToolDefinition(
            name="open_windows_setting",
            description="Open a specific Windows Settings page directly (e.g. bluetooth, wifi, display, sound, storage, apps, update) and optionally click a button on that page.",
            parameters={
                "type": "object",
                "properties": {
                    "section": {"type": "string", "description": "Settings section name."},
                    "click_after": {"type": "string", "description": "Optional button label to click after opening."},
                },
                "required": ["section"],
            },
            handler=lambda section, click_after="": ui_control.open_windows_setting(section, click_after),
        )
    )

    reg.register(
        ToolDefinition(
            name="focus_window",
            description="Bring an open application window to the front by title or process name.",
            parameters={
                "type": "object",
                "properties": {
                    "title_query": {"type": "string", "description": "Window title or app name (e.g. 'Discord', 'Chrome')."}
                },
                "required": ["title_query"],
            },
            handler=ui_control.focus_window,
        )
    )

    reg.register(
        ToolDefinition(
            name="list_ui_elements",
            description="List clickable buttons, tabs, and channel items inside the active or specified window.",
            parameters={
                "type": "object",
                "properties": {
                    "window_query": {"type": "string", "description": "Optional app/window name."}
                },
            },
            handler=lambda window_query="": ui_control.list_ui_elements(window_query),
        )
    )

    reg.register(
        ToolDefinition(
            name="click_ui_element",
            description="Single click on one visible item, button, tab, link, or YouTube video title/thumbnail on the CURRENT screen (uses UI Automation + Gemini Vision automatically).",
            parameters={
                "type": "object",
                "properties": {
                    "target_text": {"type": "string", "description": "Label of the button/channel/item to click."},
                    "window_query": {"type": "string", "description": "Optional window name to focus first."},
                },
                "required": ["target_text"],
            },
            handler=lambda target_text, window_query="": ui_control.click_ui_element(
                target_text, window_query, config=config
            ),
        )
    )

    reg.register(
        ToolDefinition(
            name="discord_join",
            description="Open/focus Discord and navigate to a specific server, text channel, and/or join a specific voice chat.",
            parameters={
                "type": "object",
                "properties": {
                    "server": {"type": "string", "description": "Optional Discord server name."},
                    "channel": {"type": "string", "description": "Optional Discord text channel name."},
                    "voice_chat": {"type": "string", "description": "Optional Discord voice chat/channel name to join."},
                },
            },
            handler=lambda server="", channel="", voice_chat="": ui_control.discord_join(
                config, server=server, channel=channel, voice_chat=voice_chat
            ),
        )
    )

    reg.register(
        ToolDefinition(
            name="discord_voice_action",
            description="Control active Discord voice call: disconnect, mute, or deafen.",
            parameters={
                "type": "object",
                "properties": {
                    "action": {"type": "string", "enum": ["disconnect", "mute", "deafen"]}
                },
                "required": ["action"],
            },
            handler=lambda action: ui_control.discord_voice_action(action, config),
        )
    )

    reg.register(
        ToolDefinition(
            name="run_ui_task",
            description="Universal autonomous PC agent: completes ANY multi-step goal inside ANY desktop app (Discord, Spotify, Steam, Chrome, VS Code, Settings, File Explorer, etc.) using local vision (qwen2.5vl:3b) + Windows UI Automation clicks, typing, scrolling, and hotkeys. Move mouse to top-left corner to abort.",
            parameters={
                "type": "object",
                "properties": {
                    "goal": {"type": "string", "description": "The full multi-step goal to accomplish across any app(s)."},
                    "max_steps": {"type": "integer", "description": "Max autonomous steps (default 10, max 12)."},
                },
                "required": ["goal"],
            },
            handler=lambda goal, max_steps=10: gui_agent.run_ui_task(
                goal,
                config,
                max_steps=max_steps,
                on_progress=on_progress,
                cancel_event=cancel_event,
            ),
        )
    )

    # ---------- Jarvis Signature Features: Overlay, Weather, Memory, Briefing, Math ----------
    reg.register(
        ToolDefinition(
            name="toggle_overlay",
            description="Show or hide the transparent full-screen Stark holographic HUD overlay.",
            parameters={
                "type": "object",
                "properties": {
                    "enabled": {"type": "boolean", "description": "True to show overlay, False to hide it."}
                },
                "required": ["enabled"],
            },
            handler=_toggle_overlay,
        )
    )

    reg.register(
        ToolDefinition(
            name="get_weather",
            description="Get live weather conditions for the user's city (or auto-detect location if omitted).",
            parameters={
                "type": "object",
                "properties": {
                    "city": {"type": "string", "description": "Optional city name."}
                },
            },
            handler=lambda city="": jarvis_extras.get_weather(city),
        )
    )

    reg.register(
        ToolDefinition(
            name="calculate",
            description="Safely evaluate a math expression (e.g. '125 * 48 / 3', '2^10').",
            parameters={
                "type": "object",
                "properties": {
                    "expression": {"type": "string", "description": "Arithmetic expression."}
                },
                "required": ["expression"],
            },
            handler=jarvis_extras.calculate,
        )
    )

    reg.register(
        ToolDefinition(
            name="quick_answer",
            description="Look up a crisp one-sentence factual summary from Wikipedia without opening a browser.",
            parameters={
                "type": "object",
                "properties": {
                    "topic": {"type": "string", "description": "Person, place, or concept to look up."}
                },
                "required": ["topic"],
            },
            handler=jarvis_extras.quick_answer,
        )
    )

    reg.register(
        ToolDefinition(
            name="remember_fact",
            description="Save a personal fact or preference into NOVA's long-term memory.",
            parameters={
                "type": "object",
                "properties": {
                    "fact": {"type": "string", "description": "Fact to remember about the user."}
                },
                "required": ["fact"],
            },
            handler=mm.remember,
        )
    )

    reg.register(
        ToolDefinition(
            name="recall_memories",
            description="Search or list facts NOVA remembers about the user.",
            parameters={
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Optional keyword to filter memories."}
                },
            },
            handler=lambda query="": mm.recall(query),
        )
    )

    reg.register(
        ToolDefinition(
            name="forget_memory",
            description="Remove a remembered fact by keyword, id, or 'all'.",
            parameters={
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Keyword, id, or 'all'."}
                },
                "required": ["query"],
            },
            handler=mm.forget,
        )
    )

    reg.register(
        ToolDefinition(
            name="morning_briefing",
            description="Deliver a concise Jarvis briefing combining time, date, weather, PC health, and active timers.",
            parameters={
                "type": "object",
                "properties": {
                    "city": {"type": "string", "description": "Optional city for weather."}
                },
            },
            handler=lambda city="": jarvis_extras.morning_briefing(
                system_ctrl.get_system_status_data,
                pm.list_timers(),
                city=city,
            ),
        )
    )

    # ---------- Scheduled Automations ----------
    reg.register(
        ToolDefinition(
            name="schedule_task",
            description="Schedule ANY NOVA command or routine to run automatically at a clock time (once or daily, e.g. 'every day at 9 am', 'at 11 pm').",
            parameters={
                "type": "object",
                "properties": {
                    "command": {"type": "string", "description": "Exact command or routine to run."},
                    "when": {"type": "string", "description": "Clock time like 'at 9 am' or 'every day at 8:30 pm'."},
                    "name": {"type": "string", "description": "Optional short label."},
                },
                "required": ["command", "when"],
            },
            handler=lambda command, when, name="": am.schedule(command, when, name),
        )
    )

    reg.register(
        ToolDefinition(
            name="list_automations",
            description="List all scheduled tasks and daily automations.",
            parameters={"type": "object", "properties": {}},
            handler=am.list_automations,
        )
    )

    reg.register(
        ToolDefinition(
            name="delete_automation",
            description="Delete a scheduled automation by name, id, or 'all'.",
            parameters={
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Name, id, or 'all'."}
                },
                "required": ["query"],
            },
            handler=am.delete_automation,
        )
    )

    # ---------- Deep-Link Shortcuts ----------
    reg.register(
        ToolDefinition(
            name="save_shortcut",
            description="Save an instant deep-link shortcut (discord://, URL, or file path) under a friendly name.",
            parameters={
                "type": "object",
                "properties": {
                    "name": {"type": "string"},
                    "target": {"type": "string"},
                },
                "required": ["name", "target"],
            },
            handler=sm.save,
        )
    )

    reg.register(
        ToolDefinition(
            name="open_shortcut",
            description="Launch a saved deep-link shortcut by name in under 0.5 seconds.",
            parameters={
                "type": "object",
                "properties": {
                    "name": {"type": "string"}
                },
                "required": ["name"],
            },
            handler=sm.open_shortcut,
        )
    )

    reg.register(
        ToolDefinition(
            name="list_shortcuts",
            description="List all saved deep-link shortcuts.",
            parameters={"type": "object", "properties": {}},
            handler=sm.list_shortcuts,
        )
    )

    reg.register(
        ToolDefinition(
            name="delete_shortcut",
            description="Delete a saved deep-link shortcut by name.",
            parameters={
                "type": "object",
                "properties": {
                    "name": {"type": "string"}
                },
                "required": ["name"],
            },
            handler=sm.delete,
        )
    )

    # ---------- Local Document / PDF Q&A ----------
    reg.register(
        ToolDefinition(
            name="ask_document",
            description="Read a local PDF, TXT, MD, CSV, or JSON file (by path or filename search) and answer a question or summarize it.",
            parameters={
                "type": "object",
                "properties": {
                    "path_or_query": {"type": "string", "description": "File path or filename."},
                    "question": {"type": "string", "description": "Question to answer or 'summarize'."},
                },
                "required": ["path_or_query", "question"],
            },
            handler=lambda path_or_query, question: doc_qa.ask_document(path_or_query, question, config),
        )
    )

    # ---------- Opt-In Screen-Monitoring Alerts ----------
    reg.register(
        ToolDefinition(
            name="watch_screen",
            description="Monitor the screen every few seconds and alert aloud when a condition appears (e.g. 'download finishes', 'match found').",
            parameters={
                "type": "object",
                "properties": {
                    "condition": {"type": "string", "description": "Visual condition to wait for."},
                    "interval_seconds": {"type": "integer", "description": "Check interval (5-60s, default 10)."},
                },
                "required": ["condition"],
            },
            handler=lambda condition, interval_seconds=10: sw.start_watching(condition, interval_seconds),
        )
    )

    reg.register(
        ToolDefinition(
            name="stop_screen_watch",
            description="Stop any active screen-monitoring watcher.",
            parameters={"type": "object", "properties": {}},
            handler=sw.stop_watching,
        )
    )

    # ---------- Gmail & Google Calendar (Optional) ----------
    reg.register(
        ToolDefinition(
            name="check_emails",
            description="Check unread Gmail messages (read-only) if configured in Settings -> Integrations.",
            parameters={
                "type": "object",
                "properties": {
                    "limit": {"type": "integer", "description": "Max unread emails to summarize (default 4)."}
                },
            },
            handler=lambda limit=4: google_workspace.check_emails(config, limit=limit),
        )
    )

    reg.register(
        ToolDefinition(
            name="get_upcoming_events",
            description="Check upcoming Google Calendar events via private iCal (.ics) feed if configured in Settings -> Integrations.",
            parameters={
                "type": "object",
                "properties": {
                    "limit": {"type": "integer", "description": "Max upcoming events (default 4)."}
                },
            },
            handler=lambda limit=4: google_workspace.get_upcoming_events(config, limit=limit),
        )
    )

    # ---------- Personal Second Brain (Local SQLite FTS5 Index) ----------
    reg.register(
        ToolDefinition(
            name="index_folder",
            description="Index a folder (e.g. 'documents', 'desktop', or a full project path) into the local Second Brain for instant offline search & Q&A.",
            parameters={
                "type": "object",
                "properties": {
                    "path_or_alias": {"type": "string", "description": "Folder path or alias."}
                },
                "required": ["path_or_alias"],
            },
            handler=lambda path_or_alias: sb.index_folder(path_or_alias),
        )
    )

    reg.register(
        ToolDefinition(
            name="ask_brain",
            description="Search your Second Brain (all saved notes, memories, and indexed docs/project files) and answer concisely.",
            parameters={
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Question or topic to search."}
                },
                "required": ["query"],
            },
            handler=lambda query: (sb.sync_notes_and_memories(pm._notes, mm._items) or sb.ask(query, config)),
        )
    )

    reg.register(
        ToolDefinition(
            name="brain_status",
            description="Check how many files and chunks are indexed in the Second Brain.",
            parameters={"type": "object", "properties": {}},
            handler=sb.status,
        )
    )

    return reg
