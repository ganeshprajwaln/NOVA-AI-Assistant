from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional, Tuple

from jarvis.config import JarvisConfig
from jarvis.tools import (
    apps,
    backup,
    browser_tabs,
    clipboard,
    diagnostics,
    doc_qa,
    downloads_cleaner,
    files_web,
    git_assistant,
    google_workspace,
    gui_agent,
    gui_auto,
    jarvis_extras,
    journal,
    media_apps,
    media_converter,
    news_markets,
    notifications,
    now_playing,
    power_ops,
    smart_home,
    snippets,
    system_ctrl,
    translator,
    ui_control,
    undo,
    vision,
    window_layouts,
)
from jarvis.tools.habits_engine import HabitEngine
from jarvis.tools.shield_mode import ShieldModeManager
from jarvis.tools.teach_routine import RoutineTeacher
from jarvis.voice.ambience import AmbiencePlayer
from jarvis.tools.app_triggers import AppTriggerManager
from jarvis.tools.automations import AutomationManager
from jarvis.tools.jarvis_extras import MemoryManager
from jarvis.tools.meeting_notes import MeetingRecorder
from jarvis.tools.plugin_loader import PluginManager
from jarvis.tools.productivity import ProductivityManager, parse_duration_seconds
from jarvis.tools.routines import RoutineManager
from jarvis.tools.screen_time import ScreenTimeTracker
from jarvis.tools.screen_watch import ScreenWatcher
from jarvis.tools.second_brain import SecondBrain
from jarvis.tools.shortcuts import ShortcutManager
from jarvis.tools.window_memory import WindowMemoryTracker, ocr_screen_now
from jarvis.voice.speaker_lock import SpeakerLock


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
        if text in {"undo", "undo that", "undo last", "undo last action", "revert that"}:
            return ("undo_last_action", {})
        if text in {"undo history", "what can i undo"}:
            return ("list_undo_history", {})
        if text in {"check for updates", "check updates", "any updates", "update nova"}:
            return ("check_for_updates", {})
        if text in {"download update", "download latest update"}:
            return ("download_update", {})
        if text in {"install update", "update and restart", "install update and restart"}:
            return ("install_update", {})
        if text in {"read text on screen", "ocr screen", "extract screen text"}:
            return ("ocr_screen", {})
        if text in {"list wol devices", "wake on lan devices", "list smart devices"}:
            return ("list_wol_devices", {})
        if text in {"list home devices", "smart home devices", "list lights"}:
            return ("ha_list_devices", {})
        if text in {"finish teaching", "stop teaching", "save taught routine"}:
            return ("finish_teaching_routine", {})
        if text in {"cancel teaching", "abort teaching"}:
            return ("cancel_teaching_routine", {})
        if text in {"list snippets", "show snippets", "my snippets"}:
            return ("list_snippets", {})
        if text in {"git status", "repo status"}:
            return ("git_status", {})
        if text in {"summarize my changes", "git diff summary", "whats changed"}:
            return ("git_diff_summary", {})
        if text in {"check github", "repo health", "github status", "check prs"}:
            return ("github_repo_health", {})
        if text in {"diagnostics", "run diagnostics", "system check", "health check", "self test"}:
            return ("run_diagnostics", {})
        if text in {"evening recap", "daily recap", "end of day recap", "recap today"}:
            return ("evening_recap", {})
        if text in {"gaming shield", "gaming shield on", "enable gaming shield"}:
            return ("engage_shield", {"mode": "gaming"})
        if text in {"focus shield", "focus shield on", "enable focus shield"}:
            return ("engage_shield", {"mode": "focus"})
        if text in {"shield off", "disable shield", "gaming shield off", "focus shield off"}:
            return ("disengage_shield", {})
        if text in {"stop ambience", "stop soundscape", "stop background sound", "stop rain"}:
            return ("stop_ambience", {})
        if text in {"play rain", "rain ambience", "rain sounds"}:
            return ("start_ambience", {"kind": "rain"})
        if text in {"play brown noise", "brown noise"}:
            return ("start_ambience", {"kind": "brown_noise"})
        if text in {"play arc hum", "arc hum", "reactor hum"}:
            return ("start_ambience", {"kind": "arc_hum"})
        if text in {"play deep space", "deep space ambience", "space drone"}:
            return ("start_ambience", {"kind": "deep_space"})
        if text in {"gpu status", "gpu temp", "gpu usage"}:
            return ("get_gpu_status", {})
        if text in {"list layouts", "show layouts", "window layouts"}:
            return ("list_layouts", {})
        if text in {"suggest habit", "what do i usually do", "habit suggestions"}:
            return ("habit_suggestions", {})
        if text in {"tech news", "latest tech news", "news headlines", "news"}:
            return ("get_news", {"topic": "tech"})
        if text in {"world news"}:
            return ("get_news", {"topic": "world"})
        if text in {"gaming news"}:
            return ("get_news", {"topic": "gaming"})
        if text in {"expense summary", "my expenses", "spending summary"}:
            return ("expense_summary", {"days": 7})
        if text in {"habit summary", "my habits"}:
            return ("habit_summary", {"days": 7})
        m = re.fullmatch(r"save\s+layout\s+(.+)", text)
        if m:
            return ("save_layout", {"name": m.group(1).strip()})
        m = re.fullmatch(r"(?:load|restore|switch\s+to)\s+layout\s+(.+)", text)
        if m:
            return ("load_layout", {"name": m.group(1).strip()})
        m = re.fullmatch(r"(?:check\s+)?(?:price\s+of\s+)?(bitcoin|btc|ethereum|eth|solana|sol|dogecoin|doge)(?:\s+price)?", text)
        if m:
            return ("get_crypto_price", {"coin": m.group(1).strip()})
        m = re.fullmatch(r"stock\s+(?:price\s+)?([a-zA-Z]{1,6})", text)
        if m:
            return ("get_stock_price", {"symbol": m.group(1).strip().upper()})
        m = re.fullmatch(r"log\s+(\d+(?:\.\d+)?)\s+(?:for|on)\s+(.+)", text)
        if m:
            return ("log_expense", {"amount": float(m.group(1)), "note": m.group(2).strip()})
        m = re.fullmatch(r"mark\s+(.+?)\s+done", text)
        if m:
            return ("log_habit", {"name": m.group(1).strip()})
        m = re.fullmatch(r"(?:start\s+)?teach(?:ing)?\s+(?:me\s+)?(?:a\s+)?routine\s+(?:named\s+|called\s+)?(.+)", text)
        if m:
            return ("start_teaching_routine", {"name": m.group(1).strip()})
        m = re.fullmatch(r"add\s+step\s+(.+)", text)
        if m:
            return ("add_taught_step", {"step": m.group(1).strip()})
        m = re.fullmatch(r"paste\s+snippet\s+(.+)", text)
        if m:
            return ("paste_snippet", {"name": m.group(1).strip()})
        m = re.fullmatch(r"translate\s+(.+?)\s+(?:to|into)\s+([a-zA-Z]+)", text)
        if m:
            return ("translate_text", {"text": m.group(1).strip(), "target_language": m.group(2).strip()})
        m = re.fullmatch(r"wake\s+(?:up\s+)?(.+)", text)
        if m and m.group(1).strip() not in {"word", "me up"}:
            return ("send_wake_on_lan", {"name_or_mac": m.group(1).strip()})
        m = re.fullmatch(r"(turn\s+on|turn\s+off|toggle)\s+(?:the\s+)?(.+?)(?:\s+light|\s+switch|\s+fan)?", text)
        if m and m.group(2).strip() not in {"overlay", "voice lock", "wake word", "notifications"}:
            act_map = {"turn on": "turn_on", "turn off": "turn_off", "toggle": "toggle"}
            return ("ha_control_device", {"device_or_entity": m.group(2).strip(), "action": act_map[m.group(1)]})
        if text in {"start focus", "start focus mode", "start pomodoro", "pomodoro"}:
            return ("start_pomodoro", {})
        if text in {"stop focus", "stop focus mode", "stop pomodoro", "end focus"}:
            return ("stop_pomodoro", {})
        if text in {"start stopwatch", "stopwatch"}:
            return ("start_stopwatch", {})
        if text in {"pause stopwatch"}:
            return ("pause_stopwatch", {})
        if text in {"resume stopwatch"}:
            return ("resume_stopwatch", {})
        if text in {"stop stopwatch", "clear stopwatch", "reset stopwatch"}:
            return ("stop_stopwatch", {})
        if text in {"clipboard history", "show clipboard history", "recent copies"}:
            return ("clipboard_history", {})
        if text in {"summarize clipboard", "summarize what i copied"}:
            return ("clipboard_ai_action", {"action": "summarize"})
        if text in {"fix grammar", "fix clipboard grammar"}:
            return ("clipboard_ai_action", {"action": "fix_grammar"})
        if text in {"organize downloads", "clean up downloads", "sort downloads"}:
            return ("organize_downloads", {})
        if text in {"preview downloads cleanup", "preview organize downloads"}:
            return ("preview_organize_downloads", {})
        if text in {"preview temp cleanup", "how much temp junk"}:
            return ("preview_temp_cleanup", {})
        if text in {"clean temp files", "clear temp files", "clean junk files"}:
            return ("clean_temp_files", {})
        if text in {"reopen tab", "reopen closed tab", "restore tab"}:
            return ("reopen_closed_tab", {})
        if text in {"list tabs", "list browser tabs", "open tabs"}:
            return ("list_browser_tabs", {})
        if text in {"summarize page", "summarize this page", "summarize webpage"}:
            return ("summarize_current_page", {})
        if text in {"read notifications", "check notifications", "any notifications"}:
            return ("read_notifications", {})
        if text in {"unmute notifications"}:
            return ("mute_notifications", {"minutes": 0})
        if text in {"list triggers", "list app triggers", "my triggers"}:
            return ("list_app_triggers", {})
        if text in {"enroll my voice", "learn my voice", "register my voice", "voice lock setup"}:
            return ("enroll_my_voice", {})
        if text in {"voice lock status"}:
            return ("voice_lock_status", {})
        if text in {"enable voice lock", "turn on voice lock", "voice lock on"}:
            return ("set_voice_lock", {"enabled": True})
        if text in {"disable voice lock", "turn off voice lock", "voice lock off"}:
            return ("set_voice_lock", {"enabled": False})
        if text in {"list plugins", "show plugins", "my plugins"}:
            return ("list_plugins", {})
        if text in {"reload plugins", "refresh plugins"}:
            return ("reload_plugins", {})
        if text in {"what song is playing", "whats playing", "what's playing", "now playing", "current song"}:
            return ("now_playing", {})
        if text in {"start phone remote", "enable phone remote", "phone remote on"}:
            return ("start_phone_remote", {})
        if text in {"stop phone remote", "disable phone remote", "phone remote off"}:
            return ("stop_phone_remote", {})
        if text in {"phone remote status", "phone remote"}:
            return ("phone_remote_status", {})
        if text in {"start meeting notes", "record meeting", "start recording notes"}:
            return ("start_meeting_notes", {})
        if text in {"stop meeting notes", "stop recording meeting", "stop and summarize"}:
            return ("stop_meeting_notes", {})
        if text in {"screen time", "screen time today", "app usage", "app usage today"}:
            return ("screen_time_summary", {"days": 1})
        if text in {"screen time this week", "weekly screen time", "top apps this week"}:
            return ("screen_time_summary", {"days": 7})
        if text in {"what was i looking at", "recent windows", "window history"}:
            return ("search_window_memory", {})
        m = re.fullmatch(r"how\s+long\s+did\s+i\s+(?:use|play)\s+(.+?)(?:\s+today)?", text)
        if m:
            return ("app_usage", {"query": m.group(1).strip(), "days": 1})
        m = re.fullmatch(r"(?:find\s+where\s+i\s+saw|when\s+did\s+i\s+see)\s+(.+)", text)
        if m:
            return ("search_window_memory", {"query": m.group(1).strip()})
        m = re.fullmatch(r"mute\s+notifications\s+for\s+(\d+)\s*(?:mins?|minutes?|hours?|hrs?|h)?", text)
        if m:
            mins = int(m.group(1))
            if "hour" in text or "hr" in text or text.endswith("h"):
                mins *= 60
            return ("mute_notifications", {"minutes": mins})
        m = re.fullmatch(r"(?:find|switch\s+to|go\s+to)\s+(?:my\s+)?(.+?)\s+tab", text)
        if m:
            return ("find_browser_tab", {"query": m.group(1).strip()})
        m = re.fullmatch(r"paste\s+(?:copy|item|clip)?\s*#?(\d+)", text)
        if m:
            return ("paste_from_history", {"index": int(m.group(1)), "paste_now": True})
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
            r"set\s+(?:a\s+)?(?:(\d+(?:\.\d+)?\s*(?:hours?|hrs?|h|minutes?|mins?|m|seconds?|secs?|s))\s+)?timer(?:\s+(?:for\s+)?(.+?))?(?:\s+(?:named|called|for)\s+(.+?))?(?:\s+(with(?:out)?\s+overlay|no\s+overlay))?",
            text,
        )
        if m:
            raw_dur = (m.group(1) or m.group(2) or "").strip()
            if raw_dur and re.search(r"\d", raw_dur):
                lbl = (m.group(3) or "Timer").strip()
                ov_flag = (m.group(4) or "").strip().lower()
                args: Dict[str, Any] = {"duration": raw_dur, "label": lbl}
                if ov_flag == "with overlay":
                    args["show_overlay"] = True
                elif ov_flag in {"without overlay", "no overlay"}:
                    args["show_overlay"] = False
                return ("set_timer", args)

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
    on_ask_timer_overlay: Optional[Callable[[str, str], bool]] = None,
    cancel_event: Optional[Any] = None,
    clipboard_history: Optional[clipboard.ClipboardHistoryManager] = None,
    app_triggers: Optional[AppTriggerManager] = None,
    notification_watcher: Optional[notifications.NotificationWatcher] = None,
    speaker_lock: Optional[SpeakerLock] = None,
    plugin_manager: Optional[PluginManager] = None,
    llm_ask: Optional[Callable[[str], str]] = None,
    on_voice_lock_changed: Optional[Callable[[bool], None]] = None,
    phone_remote: Optional[Any] = None,
    meeting_recorder: Optional[MeetingRecorder] = None,
    screen_time: Optional[ScreenTimeTracker] = None,
    window_memory: Optional[WindowMemoryTracker] = None,
    routine_teacher: Optional[RoutineTeacher] = None,
    ambience: Optional[AmbiencePlayer] = None,
    shield_mode: Optional[ShieldModeManager] = None,
) -> ToolRegistry:
    from jarvis.core import updater
    from jarvis.core.phone_remote import PhoneRemoteServer

    reg = ToolRegistry(config)
    pm = productivity or ProductivityManager()
    rm = routines or RoutineManager()
    mm = memories or MemoryManager()
    am = automations or AutomationManager()
    sm = shortcuts or ShortcutManager()
    sw = screen_watcher or ScreenWatcher(config)
    sb = second_brain or SecondBrain()
    chm = clipboard_history or clipboard.ClipboardHistoryManager()
    atm = app_triggers or AppTriggerManager()
    nw = notification_watcher or notifications.NotificationWatcher()
    sl = speaker_lock or SpeakerLock(threshold=config.speaker_lock_threshold)
    plm = plugin_manager or PluginManager()
    pr = phone_remote or PhoneRemoteServer(port=config.phone_remote_port)
    mr = meeting_recorder or MeetingRecorder(second_brain=sb)
    st = screen_time or ScreenTimeTracker()
    wm = window_memory or WindowMemoryTracker()
    rt = routine_teacher or RoutineTeacher(rm)
    amb = ambience or AmbiencePlayer()
    sh = shield_mode or ShieldModeManager(on_overlay=on_overlay_toggle, notification_watcher=nw, ambience=amb)
    he = HabitEngine()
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
    def _set_timer_tool(duration: str, label: str = "Timer", show_overlay: Optional[bool] = None) -> str:
        secs = parse_duration_seconds(duration)
        if not secs:
            return f"Couldn't understand timer duration '{duration}'. Try something like '5 minutes' or '30 seconds'."
        clean_label = (label or "Timer").strip() or "Timer"
        use_overlay = show_overlay
        if use_overlay is None:
            if on_ask_timer_overlay is not None:
                try:
                    use_overlay = bool(on_ask_timer_overlay(clean_label, duration))
                except Exception:
                    use_overlay = False
            else:
                use_overlay = False
        return pm.set_timer(duration, clean_label, show_overlay=bool(use_overlay))

    reg.register(
        ToolDefinition(
            name="set_timer",
            description="Start a persistent countdown timer (e.g. duration '5 minutes', '90 seconds', '1 hour 10 min'). Leave show_overlay omitted unless the user explicitly asked for or declined an overlay, so N.O.V.A. can ask them.",
            parameters={
                "type": "object",
                "properties": {
                    "duration": {"type": "string", "description": "Duration like '5 minutes' or '30 seconds'."},
                    "label": {"type": "string", "description": "Optional timer label."},
                    "show_overlay": {
                        "type": "boolean",
                        "description": "Optional: True only if user explicitly asked for a digital overlay, False if they explicitly declined it.",
                    },
                },
                "required": ["duration"],
            },
            handler=_set_timer_tool,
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
            description="Show or hide the lightweight floating corner HUD overlay pills (N.O.V.A. badge, resource monitor, and active STOP pill).",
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

    # ---------- Next-Gen Upgrade Pack (12 Features) ----------
    # Pomodoro / Focus Mode & Stopwatch
    reg.register(
        ToolDefinition(
            name="start_pomodoro",
            description="Start a Pomodoro / Focus session with floating overlay (default 25m work / 5m break).",
            parameters={
                "type": "object",
                "properties": {
                    "work_minutes": {"type": "integer", "description": "Focus minutes (default 25)."},
                    "break_minutes": {"type": "integer", "description": "Break minutes (default 5)."},
                    "label": {"type": "string", "description": "Optional session label."},
                    "show_overlay": {"type": "boolean", "description": "Show floating focus overlay (default True)."},
                },
            },
            handler=lambda work_minutes=25, break_minutes=5, label="Focus", show_overlay=True: pm.start_pomodoro(
                work_minutes, break_minutes, label, show_overlay
            ),
        )
    )
    reg.register(
        ToolDefinition(
            name="stop_pomodoro",
            description="Stop the active Pomodoro / Focus session.",
            parameters={"type": "object", "properties": {}},
            handler=pm.stop_pomodoro,
        )
    )
    reg.register(
        ToolDefinition(
            name="start_stopwatch",
            description="Start a persistent floating digital stopwatch.",
            parameters={
                "type": "object",
                "properties": {
                    "label": {"type": "string", "description": "Optional label."},
                    "show_overlay": {"type": "boolean", "description": "Show floating overlay (default True)."},
                },
            },
            handler=lambda label="Stopwatch", show_overlay=True: pm.start_stopwatch(label, show_overlay),
        )
    )
    reg.register(
        ToolDefinition(
            name="pause_stopwatch",
            description="Pause the active stopwatch.",
            parameters={"type": "object", "properties": {}},
            handler=pm.pause_stopwatch,
        )
    )
    reg.register(
        ToolDefinition(
            name="resume_stopwatch",
            description="Resume the paused stopwatch.",
            parameters={"type": "object", "properties": {}},
            handler=pm.resume_stopwatch,
        )
    )
    reg.register(
        ToolDefinition(
            name="stop_stopwatch",
            description="Stop and clear the stopwatch.",
            parameters={"type": "object", "properties": {}},
            handler=pm.stop_stopwatch,
        )
    )

    # GitHub Auto-Updater
    reg.register(
        ToolDefinition(
            name="check_for_updates",
            description="Check GitHub Releases for a newer version of N.O.V.A.",
            parameters={"type": "object", "properties": {}},
            handler=updater.check_for_updates,
        )
    )
    reg.register(
        ToolDefinition(
            name="download_update",
            description="Download the latest N.O.V.A. installer from GitHub Releases.",
            parameters={"type": "object", "properties": {}},
            handler=updater.download_latest_update,
        )
    )
    reg.register(
        ToolDefinition(
            name="install_update",
            description="Install the downloaded N.O.V.A. update and restart cleanly (asks confirmation first).",
            parameters={
                "type": "object",
                "properties": {"silent": {"type": "boolean", "description": "Run silently (default True)."}},
            },
            handler=lambda silent=True: updater.install_update_and_restart(silent=silent),
            requires_confirmation=lambda _args, cfg: f"Shall I install the update and restart N.O.V.A., {cfg.user_title}?",
        )
    )

    # Speaker Verification (Voice Lock)
    def _set_voice_lock_tool(enabled: bool) -> str:
        if enabled and not sl.is_enrolled():
            return "Enroll your voice first by saying 'enroll my voice'."
        config.speaker_lock_enabled = bool(enabled)
        config.save()
        if on_voice_lock_changed:
            on_voice_lock_changed(bool(enabled))
        return "Voice lock enabled, sir." if enabled else "Voice lock disabled."

    reg.register(
        ToolDefinition(
            name="enroll_my_voice",
            description="Record a short sample of the user's voice to create an offline voiceprint lock.",
            parameters={
                "type": "object",
                "properties": {
                    "duration": {"type": "number", "description": "Recording seconds (default 4)."}
                },
            },
            handler=lambda duration=4.0: sl.enroll_from_mic(duration=duration),
        )
    )
    reg.register(
        ToolDefinition(
            name="set_voice_lock",
            description="Enable or disable speaker verification voice lock.",
            parameters={
                "type": "object",
                "properties": {"enabled": {"type": "boolean"}},
                "required": ["enabled"],
            },
            handler=_set_voice_lock_tool,
        )
    )
    reg.register(
        ToolDefinition(
            name="clear_voiceprint",
            description="Delete the stored voiceprint and disable voice lock.",
            parameters={"type": "object", "properties": {}},
            handler=lambda: (on_voice_lock_changed(False) if on_voice_lock_changed else None) or sl.clear(),
        )
    )
    reg.register(
        ToolDefinition(
            name="voice_lock_status",
            description="Check whether voice lock is enrolled and active.",
            parameters={"type": "object", "properties": {}},
            handler=lambda: sl.status(enabled=config.speaker_lock_enabled),
        )
    )

    # Clipboard History & AI Actions
    reg.register(
        ToolDefinition(
            name="clipboard_history",
            description="List recently copied clipboard entries.",
            parameters={
                "type": "object",
                "properties": {"limit": {"type": "integer", "description": "Number of items (default 6)."}},
            },
            handler=lambda limit=6: chm.list_history(limit),
        )
    )
    reg.register(
        ToolDefinition(
            name="paste_from_history",
            description="Restore or paste item N from clipboard history (1 = most recent).",
            parameters={
                "type": "object",
                "properties": {
                    "index": {"type": "integer", "description": "1-based index."},
                    "paste_now": {"type": "boolean", "description": "Press Ctrl+V immediately (default False)."},
                },
                "required": ["index"],
            },
            handler=lambda index, paste_now=False: chm.restore_item(index, paste_now=paste_now),
        )
    )
    reg.register(
        ToolDefinition(
            name="clipboard_ai_action",
            description="Run an AI action on clipboard text: summarize, fix_grammar, translate, explain, or bullet_points.",
            parameters={
                "type": "object",
                "properties": {
                    "action": {"type": "string", "description": "Action name."},
                    "target_language": {"type": "string", "description": "Language for translate (default English)."},
                },
                "required": ["action"],
            },
            handler=lambda action, target_language="English": clipboard.clipboard_ai_action(
                action, llm_ask=llm_ask, target_language=target_language
            ),
        )
    )

    # Undo Last Action
    reg.register(
        ToolDefinition(
            name="undo_last_action",
            description="Undo the most recent reversible action (volume, mute, brightness, file move/create, Downloads organize).",
            parameters={"type": "object", "properties": {}},
            handler=undo.GLOBAL_UNDO.undo_last,
        )
    )
    reg.register(
        ToolDefinition(
            name="list_undo_history",
            description="List recent actions that can be undone.",
            parameters={"type": "object", "properties": {}},
            handler=undo.GLOBAL_UNDO.list_history,
        )
    )

    # Game/App Auto-Triggers
    reg.register(
        ToolDefinition(
            name="add_app_trigger",
            description="Auto-run a N.O.V.A. command whenever a specific app or game launches or closes.",
            parameters={
                "type": "object",
                "properties": {
                    "process_name": {"type": "string", "description": "Process or app name (e.g. 'valorant', 'spotify.exe')."},
                    "on_launch_cmd": {"type": "string", "description": "Command to run when app opens."},
                    "on_close_cmd": {"type": "string", "description": "Optional command to run when app closes."},
                    "name": {"type": "string", "description": "Friendly trigger name."},
                },
                "required": ["process_name"],
            },
            handler=atm.add_trigger,
        )
    )
    reg.register(
        ToolDefinition(
            name="list_app_triggers",
            description="List configured app launch/close auto-triggers.",
            parameters={"type": "object", "properties": {}},
            handler=atm.list_triggers,
        )
    )
    reg.register(
        ToolDefinition(
            name="remove_app_trigger",
            description="Remove an app auto-trigger by name or process.",
            parameters={
                "type": "object",
                "properties": {"name_or_process": {"type": "string"}},
                "required": ["name_or_process"],
            },
            handler=atm.remove_trigger,
        )
    )

    # Live Toast Notification Reader
    reg.register(
        ToolDefinition(
            name="read_notifications",
            description="Read recent Windows toast notifications aloud.",
            parameters={
                "type": "object",
                "properties": {"limit": {"type": "integer", "description": "Max notifications (default 4)."}},
            },
            handler=lambda limit=4: notifications.read_notifications_now(limit),
        )
    )
    reg.register(
        ToolDefinition(
            name="set_notification_reader",
            description="Turn live background toast notification reading on or off.",
            parameters={
                "type": "object",
                "properties": {"enabled": {"type": "boolean"}},
                "required": ["enabled"],
            },
            handler=lambda enabled: (
                setattr(config, "notification_reader_enabled", bool(enabled)),
                config.save(),
                nw.set_enabled(bool(enabled)),
            )[2],
        )
    )
    reg.register(
        ToolDefinition(
            name="mute_notifications",
            description="Mute spoken notifications for N minutes (0 to unmute).",
            parameters={
                "type": "object",
                "properties": {"minutes": {"type": "integer", "description": "Minutes to mute (0 = unmute)."}},
                "required": ["minutes"],
            },
            handler=lambda minutes: nw.unmute() if int(minutes) <= 0 else nw.mute_for(minutes),
        )
    )

    # Smart Downloads Organizer & Disk Cleanup
    reg.register(
        ToolDefinition(
            name="preview_organize_downloads",
            description="Preview how files in Downloads would be organized by category without moving anything.",
            parameters={"type": "object", "properties": {}},
            handler=downloads_cleaner.preview_organize_downloads,
        )
    )
    reg.register(
        ToolDefinition(
            name="organize_downloads",
            description="Sort top-level files in Downloads into Images, Documents, Videos, Audio, Installers, Archives, Code, Other (undoable).",
            parameters={"type": "object", "properties": {}},
            handler=downloads_cleaner.organize_downloads,
        )
    )
    reg.register(
        ToolDefinition(
            name="preview_temp_cleanup",
            description="Preview how many old temp files and MB can be safely cleaned.",
            parameters={"type": "object", "properties": {}},
            handler=downloads_cleaner.preview_temp_cleanup,
        )
    )
    reg.register(
        ToolDefinition(
            name="clean_temp_files",
            description="Clean old temporary files (>24h) in %TEMP% to free disk space (asks confirmation first).",
            parameters={"type": "object", "properties": {}},
            handler=downloads_cleaner.clean_temp_files,
            requires_confirmation=lambda _args, cfg: f"Shall I clean old temporary files, {cfg.user_title}?",
        )
    )

    # Two-Way Email & Calendar
    reg.register(
        ToolDefinition(
            name="draft_email",
            description="Save an email draft locally (and to Gmail Drafts if configured).",
            parameters={
                "type": "object",
                "properties": {
                    "to": {"type": "string"},
                    "subject": {"type": "string"},
                    "body": {"type": "string"},
                },
                "required": ["to", "subject", "body"],
            },
            handler=lambda to, subject, body: google_workspace.draft_email(to, subject, body, config=config),
        )
    )
    reg.register(
        ToolDefinition(
            name="send_email",
            description="Send an email via Gmail SMTP (ALWAYS asks user voice confirmation before sending).",
            parameters={
                "type": "object",
                "properties": {
                    "to": {"type": "string"},
                    "subject": {"type": "string"},
                    "body": {"type": "string"},
                },
                "required": ["to", "subject", "body"],
            },
            handler=lambda to, subject, body: google_workspace.send_email(config, to, subject, body),
            requires_confirmation=lambda args, cfg: f"Shall I send that email to {args.get('to', 'recipient')}, {cfg.user_title}?",
        )
    )
    reg.register(
        ToolDefinition(
            name="add_calendar_event",
            description="Create a calendar event (stored locally + exported as .ics and shown in upcoming events).",
            parameters={
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "when": {"type": "string", "description": "e.g. 'at 5 pm', 'in 2 hours', or '2027-01-05 14:30'."},
                    "duration_minutes": {"type": "integer", "description": "Duration in minutes (default 60)."},
                    "description": {"type": "string"},
                },
                "required": ["title", "when"],
            },
            handler=google_workspace.add_calendar_event,
        )
    )

    # Browser Tab Control
    reg.register(
        ToolDefinition(
            name="reopen_closed_tab",
            description="Reopen the last closed browser tab (Ctrl+Shift+T).",
            parameters={"type": "object", "properties": {}},
            handler=browser_tabs.reopen_closed_tab,
        )
    )
    reg.register(
        ToolDefinition(
            name="list_browser_tabs",
            description="List open tab titles across running browsers.",
            parameters={"type": "object", "properties": {}},
            handler=browser_tabs.list_browser_tabs,
        )
    )
    reg.register(
        ToolDefinition(
            name="find_browser_tab",
            description="Find and switch to an open browser tab by title keyword.",
            parameters={
                "type": "object",
                "properties": {"query": {"type": "string"}},
                "required": ["query"],
            },
            handler=browser_tabs.find_browser_tab,
        )
    )
    reg.register(
        ToolDefinition(
            name="summarize_current_page",
            description="Read the URL of the active browser tab and summarize the webpage.",
            parameters={"type": "object", "properties": {}},
            handler=lambda: browser_tabs.summarize_current_page(llm_ask=llm_ask),
        )
    )

    # Drop-In Plugins
    reg.register(
        ToolDefinition(
            name="list_plugins",
            description="List custom drop-in Python plugins loaded from %LOCALAPPDATA%\\Jarvis\\plugins.",
            parameters={"type": "object", "properties": {}},
            handler=plm.summary,
        )
    )
    reg.register(
        ToolDefinition(
            name="reload_plugins",
            description="Reload all drop-in Python plugins from %LOCALAPPDATA%\\Jarvis\\plugins.",
            parameters={"type": "object", "properties": {}},
            handler=lambda: f"Reloaded {plm.load_into(reg)} plugin(s). {plm.summary()}",
        )
    )

    # ---------- v1.1 Companion Pack: Now Playing, Phone Remote, Meetings, Screen Time, Window Memory ----------
    reg.register(
        ToolDefinition(
            name="now_playing",
            description="Report the currently playing song or video from Windows media controls.",
            parameters={"type": "object", "properties": {}},
            handler=now_playing.get_now_playing,
        )
    )
    reg.register(
        ToolDefinition(
            name="start_phone_remote",
            description="Start the PIN-protected local Wi-Fi web remote for phone control.",
            parameters={"type": "object", "properties": {}},
            handler=pr.start,
        )
    )
    reg.register(
        ToolDefinition(
            name="stop_phone_remote",
            description="Stop the local Wi-Fi phone remote server.",
            parameters={"type": "object", "properties": {}},
            handler=pr.stop,
        )
    )
    reg.register(
        ToolDefinition(
            name="phone_remote_status",
            description="Show the local phone remote URL and PIN status.",
            parameters={"type": "object", "properties": {}},
            handler=pr.status,
        )
    )
    reg.register(
        ToolDefinition(
            name="start_meeting_notes",
            description="Start recording meeting/lecture audio for offline Whisper transcription and summary.",
            parameters={
                "type": "object",
                "properties": {"title": {"type": "string", "description": "Optional meeting title."}},
            },
            handler=lambda title="meeting": mr.start(title),
        )
    )
    reg.register(
        ToolDefinition(
            name="stop_meeting_notes",
            description="Stop recording meeting audio, transcribe with Whisper, save to Second Brain, and summarize.",
            parameters={"type": "object", "properties": {}},
            handler=lambda: mr.stop_and_summarize(llm_ask=llm_ask),
        )
    )
    reg.register(
        ToolDefinition(
            name="screen_time_summary",
            description="Show top used apps today or over the last N days (100% local SQLite tracking).",
            parameters={
                "type": "object",
                "properties": {"days": {"type": "integer", "description": "Number of days (default 1)."}},
            },
            handler=lambda days=1: st.summary(days),
        )
    )
    reg.register(
        ToolDefinition(
            name="app_usage",
            description="Check how long a specific app or game was used today or over the last N days.",
            parameters={
                "type": "object",
                "properties": {
                    "query": {"type": "string"},
                    "days": {"type": "integer", "description": "Number of days (default 1)."},
                },
                "required": ["query"],
            },
            handler=lambda query, days=1: st.app_usage(query, days),
        )
    )
    reg.register(
        ToolDefinition(
            name="search_window_memory",
            description="Search the opt-in local log of recently viewed window titles and OCR text.",
            parameters={
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Keyword to search (optional)."},
                    "limit": {"type": "integer", "description": "Max results (default 5)."},
                },
            },
            handler=lambda query="", limit=5: wm.search(query, limit),
        )
    )
    reg.register(
        ToolDefinition(
            name="ocr_screen",
            description="Extract visible text from the current screen using offline Windows OCR.",
            parameters={"type": "object", "properties": {}},
            handler=ocr_screen_now,
        )
    )

    # ---------- v1.2 Wake-on-LAN & Smart Home (Home Assistant) ----------
    reg.register(
        ToolDefinition(
            name="save_wol_device",
            description="Save a PC/device name and MAC address for Wake-on-LAN.",
            parameters={
                "type": "object",
                "properties": {
                    "name": {"type": "string"},
                    "mac": {"type": "string", "description": "Format AA:BB:CC:DD:EE:FF"},
                },
                "required": ["name", "mac"],
            },
            handler=smart_home.save_wol_device,
        )
    )
    reg.register(
        ToolDefinition(
            name="list_wol_devices",
            description="List saved Wake-on-LAN devices.",
            parameters={"type": "object", "properties": {}},
            handler=smart_home.list_wol_devices,
        )
    )
    reg.register(
        ToolDefinition(
            name="send_wake_on_lan",
            description="Send a Wake-on-LAN magic packet to turn on a saved PC or MAC address.",
            parameters={
                "type": "object",
                "properties": {"name_or_mac": {"type": "string"}},
                "required": ["name_or_mac"],
            },
            handler=smart_home.send_wake_on_lan,
        )
    )
    reg.register(
        ToolDefinition(
            name="ha_list_devices",
            description="List smart home devices (lights, switches, fans, scenes) from Home Assistant.",
            parameters={
                "type": "object",
                "properties": {"domain": {"type": "string", "description": "Optional domain like 'light' or 'switch'."}},
            },
            handler=lambda domain="": smart_home.ha_list_devices(config, domain=domain),
        )
    )
    reg.register(
        ToolDefinition(
            name="ha_control_device",
            description="Turn on, turn off, or toggle a Home Assistant smart home device or scene.",
            parameters={
                "type": "object",
                "properties": {
                    "device_or_entity": {"type": "string"},
                    "action": {"type": "string", "enum": ["turn_on", "turn_off", "toggle"]},
                },
                "required": ["device_or_entity"],
            },
            handler=lambda device_or_entity, action="toggle": smart_home.ha_control_device(
                config, device_or_entity, action
            ),
        )
    )

    # Auto-load user drop-in plugins on registry build
    # ---------- v1.3 Power Pack: GPU, Teach Routine, Snippets, Translator, Git, Backup, Diagnostics, Ambience, Shield, Recap ----------
    def _gpu_status_tool() -> str:
        g = system_ctrl.get_gpu_stats()
        if not g:
            return "No NVIDIA GPU telemetry detected."
        return f"{g['name']}: {g['gpu_percent']}% load, {g['gpu_temp']}°C, {g['vram_used_mb']}/{g['vram_total_mb']} MB VRAM."

    def _evening_recap_tool() -> str:
        pomo = pm.get_pomodoro_state()
        cycles = int(pomo.get("cycles_done", 0)) if pomo else 0
        parts = [
            f"Evening recap, {config.user_title}.",
            st.summary(1),
            f"Focus sessions completed: {cycles}." if cycles else "",
            pm.list_timers(),
            google_workspace.get_upcoming_events(config, limit=3),
        ]
        return " ".join(p for p in parts if p)

    reg.register(
        ToolDefinition(
            name="get_gpu_status",
            description="Report live NVIDIA GPU utilization, temperature, and VRAM usage.",
            parameters={"type": "object", "properties": {}},
            handler=_gpu_status_tool,
        )
    )
    reg.register(
        ToolDefinition(
            name="start_teaching_routine",
            description="Start 'teach me' mode to record spoken/typed steps into a named routine.",
            parameters={"type": "object", "properties": {"name": {"type": "string"}}, "required": ["name"]},
            handler=rt.start,
        )
    )
    reg.register(
        ToolDefinition(
            name="add_taught_step",
            description="Add a step to the currently taught routine.",
            parameters={"type": "object", "properties": {"step": {"type": "string"}}, "required": ["step"]},
            handler=rt.add_step,
        )
    )
    reg.register(
        ToolDefinition(
            name="finish_teaching_routine",
            description="Save the currently taught routine.",
            parameters={"type": "object", "properties": {}},
            handler=rt.finish,
        )
    )
    reg.register(
        ToolDefinition(
            name="cancel_teaching_routine",
            description="Cancel teaching mode without saving.",
            parameters={"type": "object", "properties": {}},
            handler=rt.cancel,
        )
    )
    reg.register(
        ToolDefinition(
            name="save_snippet",
            description="Save a reusable text snippet/template to the snippet vault.",
            parameters={
                "type": "object",
                "properties": {"name": {"type": "string"}, "text": {"type": "string"}},
                "required": ["name", "text"],
            },
            handler=snippets.save_snippet,
        )
    )
    reg.register(
        ToolDefinition(
            name="list_snippets",
            description="List saved text snippets.",
            parameters={"type": "object", "properties": {}},
            handler=snippets.list_snippets,
        )
    )
    reg.register(
        ToolDefinition(
            name="delete_snippet",
            description="Delete a saved text snippet by name.",
            parameters={"type": "object", "properties": {"name": {"type": "string"}}, "required": ["name"]},
            handler=snippets.delete_snippet,
        )
    )
    reg.register(
        ToolDefinition(
            name="paste_snippet",
            description="Copy and paste a saved snippet into the active window.",
            parameters={
                "type": "object",
                "properties": {
                    "name": {"type": "string"},
                    "paste_now": {"type": "boolean", "description": "Press Ctrl+V (default True)."},
                },
                "required": ["name"],
            },
            handler=lambda name, paste_now=True: snippets.paste_snippet(name, paste_now=paste_now),
        )
    )
    reg.register(
        ToolDefinition(
            name="translate_text",
            description="Translate text into another language and copy it to the clipboard.",
            parameters={
                "type": "object",
                "properties": {"text": {"type": "string"}, "target_language": {"type": "string"}},
                "required": ["text"],
            },
            handler=lambda text, target_language="Spanish": translator.translate_text(
                text, target_language=target_language, llm_ask=llm_ask
            ),
        )
    )
    reg.register(
        ToolDefinition(
            name="git_status",
            description="Check git branch and changed files in a project folder.",
            parameters={"type": "object", "properties": {"path": {"type": "string"}}},
            handler=git_assistant.git_status,
        )
    )
    reg.register(
        ToolDefinition(
            name="git_diff_summary",
            description="Summarize uncommitted git changes in a project folder.",
            parameters={"type": "object", "properties": {"path": {"type": "string"}}},
            handler=lambda path="": git_assistant.git_diff_summary(path, llm_ask=llm_ask),
        )
    )
    reg.register(
        ToolDefinition(
            name="github_repo_health",
            description="Check open PR count and latest CI status on a public GitHub repo.",
            parameters={"type": "object", "properties": {"repo": {"type": "string"}}},
            handler=git_assistant.github_repo_health,
        )
    )
    reg.register(
        ToolDefinition(
            name="export_backup",
            description="Export an encrypted password-protected backup of all N.O.V.A. data.",
            parameters={
                "type": "object",
                "properties": {"password": {"type": "string"}, "out_path": {"type": "string"}},
                "required": ["password"],
            },
            handler=backup.export_encrypted_backup,
        )
    )
    reg.register(
        ToolDefinition(
            name="restore_backup",
            description="Restore N.O.V.A. data from an encrypted .nbak backup file (asks confirmation first).",
            parameters={
                "type": "object",
                "properties": {"backup_path": {"type": "string"}, "password": {"type": "string"}},
                "required": ["backup_path", "password"],
            },
            handler=backup.restore_encrypted_backup,
            requires_confirmation=lambda _args, cfg: f"Shall I restore that backup over your local data, {cfg.user_title}?",
        )
    )
    reg.register(
        ToolDefinition(
            name="run_diagnostics",
            description="Run a quick health check on mic, wake word, Piper TTS, AI brains, GPU, and disk.",
            parameters={"type": "object", "properties": {}},
            handler=lambda: diagnostics.run_diagnostics(config),
        )
    )
    reg.register(
        ToolDefinition(
            name="start_ambience",
            description="Play offline ambient focus soundscape: arc_hum, rain, brown_noise, or deep_space.",
            parameters={
                "type": "object",
                "properties": {
                    "kind": {"type": "string", "description": "arc_hum, rain, brown_noise, or deep_space."},
                    "volume": {"type": "number", "description": "Volume 0.05 to 1.0."},
                },
            },
            handler=lambda kind="arc_hum", volume=0.45: amb.start(kind, volume),
        )
    )
    reg.register(
        ToolDefinition(
            name="stop_ambience",
            description="Stop playing any ambient focus soundscape.",
            parameters={"type": "object", "properties": {}},
            handler=amb.stop,
        )
    )
    reg.register(
        ToolDefinition(
            name="engage_shield",
            description="Engage gaming or focus shield mode (HUD overlay on, silence notifications, optional ambience).",
            parameters={
                "type": "object",
                "properties": {"mode": {"type": "string", "enum": ["gaming", "focus"]}},
            },
            handler=lambda mode="gaming": sh.engage(mode),
        )
    )
    reg.register(
        ToolDefinition(
            name="disengage_shield",
            description="Disengage shield mode and restore previous settings.",
            parameters={"type": "object", "properties": {}},
            handler=sh.disengage,
        )
    )
    reg.register(
        ToolDefinition(
            name="evening_recap",
            description="Deliver an evening recap with screen time, focus cycles, timers, and upcoming events.",
            parameters={"type": "object", "properties": {}},
            handler=_evening_recap_tool,
        )
    )

    # ---------- v1.4 Pack: Window Layouts, Habits Engine, Media Converter, News/Markets, Journal ----------
    reg.register(
        ToolDefinition(
            name="save_layout",
            description="Save exact desktop window positions/sizes as a named layout workspace.",
            parameters={"type": "object", "properties": {"name": {"type": "string"}}, "required": ["name"]},
            handler=window_layouts.save_layout,
        )
    )
    reg.register(
        ToolDefinition(
            name="load_layout",
            description="Restore a saved multi-window layout workspace.",
            parameters={"type": "object", "properties": {"name": {"type": "string"}}, "required": ["name"]},
            handler=window_layouts.load_layout,
        )
    )
    reg.register(
        ToolDefinition(
            name="list_layouts",
            description="List saved window layout workspaces.",
            parameters={"type": "object", "properties": {}},
            handler=window_layouts.list_layouts,
        )
    )
    reg.register(
        ToolDefinition(
            name="delete_layout",
            description="Delete a saved window layout workspace.",
            parameters={"type": "object", "properties": {"name": {"type": "string"}}, "required": ["name"]},
            handler=window_layouts.delete_layout,
        )
    )
    reg.register(
        ToolDefinition(
            name="habit_suggestions",
            description="Suggest apps or routines based on locally learned hourly habits.",
            parameters={"type": "object", "properties": {}},
            handler=lambda: he.suggest(),
        )
    )
    reg.register(
        ToolDefinition(
            name="convert_image",
            description="Convert an image between PNG, JPG, WEBP, BMP, and ICO formats.",
            parameters={
                "type": "object",
                "properties": {"source": {"type": "string"}, "target_format": {"type": "string"}},
                "required": ["source", "target_format"],
            },
            handler=media_converter.convert_image,
        )
    )
    reg.register(
        ToolDefinition(
            name="merge_pdfs",
            description="Merge two or more PDF files into one.",
            parameters={
                "type": "object",
                "properties": {
                    "sources": {"type": "array", "items": {"type": "string"}},
                    "output_name": {"type": "string"},
                },
                "required": ["sources"],
            },
            handler=media_converter.merge_pdfs,
        )
    )
    reg.register(
        ToolDefinition(
            name="split_pdf",
            description="Extract a page range from a PDF into a new file.",
            parameters={
                "type": "object",
                "properties": {
                    "source": {"type": "string"},
                    "start_page": {"type": "integer"},
                    "end_page": {"type": "integer"},
                },
                "required": ["source", "start_page", "end_page"],
            },
            handler=media_converter.split_pdf,
        )
    )
    reg.register(
        ToolDefinition(
            name="extract_audio",
            description="Extract MP3 audio from a video file (requires FFmpeg).",
            parameters={"type": "object", "properties": {"source": {"type": "string"}}, "required": ["source"]},
            handler=media_converter.extract_audio,
        )
    )
    reg.register(
        ToolDefinition(
            name="compress_video",
            description="Compress a video file for easy Discord sharing (requires FFmpeg).",
            parameters={"type": "object", "properties": {"source": {"type": "string"}}, "required": ["source"]},
            handler=media_converter.compress_video_for_discord,
        )
    )
    reg.register(
        ToolDefinition(
            name="get_news",
            description="Read top headlines from RSS feeds (tech, world, science, gaming).",
            parameters={
                "type": "object",
                "properties": {
                    "topic": {"type": "string", "description": "tech, world, science, or gaming."},
                    "limit": {"type": "integer"},
                },
            },
            handler=lambda topic="tech", limit=4: news_markets.get_news_headlines(topic, limit),
        )
    )
    reg.register(
        ToolDefinition(
            name="get_crypto_price",
            description="Get live cryptocurrency price via CoinGecko (e.g. bitcoin, ethereum, solana).",
            parameters={
                "type": "object",
                "properties": {"coin": {"type": "string"}, "currency": {"type": "string"}},
            },
            handler=news_markets.get_crypto_price,
        )
    )
    reg.register(
        ToolDefinition(
            name="get_stock_price",
            description="Get live stock ticker quote (e.g. NVDA, AAPL, TSLA).",
            parameters={"type": "object", "properties": {"symbol": {"type": "string"}}, "required": ["symbol"]},
            handler=news_markets.get_stock_price,
        )
    )
    reg.register(
        ToolDefinition(
            name="log_expense",
            description="Log a personal expense locally (e.g. 250 for lunch).",
            parameters={
                "type": "object",
                "properties": {
                    "amount": {"type": "number"},
                    "category": {"type": "string"},
                    "note": {"type": "string"},
                },
                "required": ["amount"],
            },
            handler=journal.log_expense,
        )
    )
    reg.register(
        ToolDefinition(
            name="expense_summary",
            description="Summarize locally logged expenses over the last N days.",
            parameters={"type": "object", "properties": {"days": {"type": "integer"}}},
            handler=journal.expense_summary,
        )
    )
    reg.register(
        ToolDefinition(
            name="log_habit",
            description="Mark a daily habit as completed (e.g. workout, reading).",
            parameters={"type": "object", "properties": {"name": {"type": "string"}}, "required": ["name"]},
            handler=journal.log_habit,
        )
    )
    reg.register(
        ToolDefinition(
            name="habit_summary",
            description="Show habit completion counts over the last N days.",
            parameters={"type": "object", "properties": {"days": {"type": "integer"}}},
            handler=journal.habit_summary,
        )
    )

    try:
        plm.load_into(reg)
    except Exception:
        pass

    return reg
