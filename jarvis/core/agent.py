from __future__ import annotations

import json
import platform
import re
import threading
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional

from jarvis.config import JarvisConfig
from jarvis.core.gemini_client import (
    GeminiClient,
    GeminiError,
    ollama_tools_to_gemini,
    resolve_gemini_key,
)
from jarvis.core.ollama_client import OllamaClient, OllamaError
from jarvis.tools.automations import AutomationManager
from jarvis.tools.jarvis_extras import MemoryManager
from jarvis.tools.productivity import ProductivityManager
from jarvis.tools.routines import RoutineManager
from jarvis.tools.screen_watch import ScreenWatcher
from jarvis.tools.second_brain import SecondBrain
from jarvis.tools.shortcuts import ShortcutManager
from jarvis.tools.registry import ToolRegistry, build_default_registry

_HALLUCINATED_ACTION_RE = re.compile(
    r"^(?:opened|closed|emptied|performed system action|volume set|audio muted|audio unmuted|"
    r"pc locked|screenshot saved|screen brightness set|putting pc to sleep|shutdown scheduled|"
    r"restart scheduled|toggled play/pause|skipped to next track)\b",
    re.IGNORECASE,
)


class JarvisAgent:
    def __init__(
        self,
        config: JarvisConfig,
        confirm_callback: Optional[Callable[[str, str, Dict[str, Any]], bool]] = None,
        on_tool_event: Optional[Callable[[str, Dict[str, Any], str], None]] = None,
        on_status: Optional[Callable[[str], None]] = None,
        on_progress: Optional[Callable[[str], None]] = None,
        productivity: Optional[ProductivityManager] = None,
        routines: Optional[RoutineManager] = None,
        memories: Optional[MemoryManager] = None,
        automations: Optional[AutomationManager] = None,
        shortcuts: Optional[ShortcutManager] = None,
        screen_watcher: Optional[ScreenWatcher] = None,
        second_brain: Optional[SecondBrain] = None,
        on_overlay_toggle: Optional[Callable[[bool], None]] = None,
        on_ask_timer_overlay: Optional[Callable[[str, str], bool]] = None,
        cancel_event: Optional[threading.Event] = None,
        clipboard_history=None,
        app_triggers=None,
        notification_watcher=None,
        speaker_lock=None,
        plugin_manager=None,
        on_voice_lock_changed: Optional[Callable[[bool], None]] = None,
        phone_remote=None,
        meeting_recorder=None,
        screen_time=None,
        window_memory=None,
        routine_teacher=None,
        ambience=None,
        shield_mode=None,
    ) -> None:
        self.config = config
        self.productivity = productivity
        self.routines = routines
        self.memories = memories or MemoryManager()
        self.automations = automations
        self.shortcuts = shortcuts
        self.screen_watcher = screen_watcher
        self.second_brain = second_brain
        self.on_progress = on_progress
        self.on_overlay_toggle = on_overlay_toggle
        self.on_ask_timer_overlay = on_ask_timer_overlay
        self.clipboard_history = clipboard_history
        self.app_triggers = app_triggers
        self.notification_watcher = notification_watcher
        self.speaker_lock = speaker_lock
        self.plugin_manager = plugin_manager
        self.on_voice_lock_changed = on_voice_lock_changed
        self.phone_remote = phone_remote
        self.meeting_recorder = meeting_recorder
        self.screen_time = screen_time
        self.window_memory = window_memory
        self.routine_teacher = routine_teacher
        self.ambience = ambience
        self.shield_mode = shield_mode
        self.cancel_event = cancel_event or threading.Event()
        self.client = OllamaClient(config.ollama_host)
        self.gemini = GeminiClient(config.gemini_api_key, config.gemini_model)
        self.registry: ToolRegistry = build_default_registry(
            config,
            productivity=self.productivity,
            routines=self.routines,
            memories=self.memories,
            automations=self.automations,
            shortcuts=self.shortcuts,
            screen_watcher=self.screen_watcher,
            second_brain=self.second_brain,
            on_progress=self.on_progress,
            on_overlay_toggle=self.on_overlay_toggle,
            on_ask_timer_overlay=self.on_ask_timer_overlay,
            cancel_event=self.cancel_event,
            clipboard_history=self.clipboard_history,
            app_triggers=self.app_triggers,
            notification_watcher=self.notification_watcher,
            speaker_lock=self.speaker_lock,
            plugin_manager=self.plugin_manager,
            llm_ask=self.quick_llm_ask,
            on_voice_lock_changed=self.on_voice_lock_changed,
            phone_remote=self.phone_remote,
            meeting_recorder=self.meeting_recorder,
            screen_time=self.screen_time,
            window_memory=self.window_memory,
            routine_teacher=self.routine_teacher,
            ambience=self.ambience,
            shield_mode=self.shield_mode,
        )
        self.confirm_callback = confirm_callback
        self.on_tool_event = on_tool_event
        self.on_status = on_status
        self.history: List[Dict[str, Any]] = []
        self._gemini_history: List[Dict[str, Any]] = []

    def quick_llm_ask(self, prompt: str) -> str:
        """One-shot short LLM helper for clipboard AI actions and webpage summarization."""
        if (self.config.ai_provider or "gemini").lower() == "gemini" and resolve_gemini_key(self.config.gemini_api_key):
            try:
                res = self.gemini.generate(
                    contents=[{"role": "user", "parts": [{"text": prompt}]}],
                    system_prompt="Respond concisely with zero markdown unless asked.",
                    temperature=0.2,
                )
                parts = (res.get("candidates") or [{}])[0].get("content", {}).get("parts") or []
                text = " ".join(str(p.get("text", "")).strip() for p in parts if p.get("text")).strip()
                if text:
                    return text
            except Exception:
                pass
        try:
            resp = self.client.chat(
                model=self.config.ollama_model,
                messages=[{"role": "user", "content": prompt}],
                tools=[],
                temperature=0.2,
            )
            return str((resp.get("message") or {}).get("content") or "").strip()
        except Exception as exc:
            raise RuntimeError(f"AI model unavailable: {exc}") from exc

    def reload_config(self, config: JarvisConfig) -> None:
        self.config = config
        self.client.set_host(config.ollama_host)
        self.gemini.configure(config.gemini_api_key, config.gemini_model)
        self.registry = build_default_registry(
            config,
            productivity=self.productivity,
            routines=self.routines,
            memories=self.memories,
            automations=self.automations,
            shortcuts=self.shortcuts,
            screen_watcher=self.screen_watcher,
            second_brain=self.second_brain,
            on_progress=self.on_progress,
            on_overlay_toggle=self.on_overlay_toggle,
            on_ask_timer_overlay=self.on_ask_timer_overlay,
            cancel_event=self.cancel_event,
            clipboard_history=self.clipboard_history,
            app_triggers=self.app_triggers,
            notification_watcher=self.notification_watcher,
            speaker_lock=self.speaker_lock,
            plugin_manager=self.plugin_manager,
            llm_ask=self.quick_llm_ask,
            on_voice_lock_changed=self.on_voice_lock_changed,
            phone_remote=self.phone_remote,
            meeting_recorder=self.meeting_recorder,
            screen_time=self.screen_time,
            window_memory=self.window_memory,
            routine_teacher=self.routine_teacher,
            ambience=self.ambience,
            shield_mode=self.shield_mode,
        )

    def clear_history(self) -> None:
        self.history.clear()
        self._gemini_history.clear()

    def _system_prompt(self) -> str:
        now = datetime.now().strftime("%A, %B %d, %Y %I:%M %p")
        os_info = f"{platform.system()} {platform.release()}"
        mem_block = self.memories.prompt_block() if self.memories else ""
        return (
            f"You are {self.config.assistant_name}, modeled closely after Tony Stark's J.A.R.V.I.S. — "
            f"poised, razor-sharp, subtly witty, loyal, and hyper-competent, operating natively on {os_info}.\n"
            f"Address the user gracefully as '{self.config.user_title}' when natural (never awkwardly in every clause).\n"
            f"Current local time: {now}.\n"
            f"{mem_block}"
            "Voice & Style:\n"
            "- Speak like a calm, confident butler-AI: crisp, refined, understated British polish "
            "(e.g., 'Right away, sir.', 'All set.', 'Discord is up—joining General now.', 'CPU is calm at 12%, RAM at half capacity.').\n"
            "- Keep EVERY reply very short (one clean sentence, under 15 words) and effortless for speech. Zero markdown, zero symbols.\n"
            "- Never read out raw file paths, PIDs, decimal percentages, or long lists unless explicitly asked.\n"
            "Execution Rules:\n"
            "- Whenever the user asks to control the PC, CALL the right tool immediately instead of describing what you would do.\n"
            "- Chain multiple tools seamlessly when a request has multiple steps.\n"
            "- For multi-step workflows inside ANY desktop app, call run_ui_task with the full user goal. Use discord_join for Discord servers/channels/voice, and open_windows_setting for Windows Settings pages.\n"
            "- When the user asks to click or play a specific video, thumbnail, link, or button visible on screen (e.g., 'play Gladiator trailer' while YouTube is open), call click_ui_element with that title so Gemini Vision clicks it directly.\n"
            "- CRITICAL: Never claim an action succeeded unless a tool actually executed and confirmed it in this turn. If cancelled or failed, state it honestly and briefly."
        )

    def _execute_with_confirmation(self, name: str, args: Dict[str, Any]) -> str:
        prompt = self.registry.confirmation_message(name, args)
        if prompt:
            if self.confirm_callback is None:
                result = f"Cancelled '{name}' because confirmation is required."
            else:
                approved = self.confirm_callback(name, prompt, args)
                if not approved:
                    result = f"Action '{name}' cancelled by user."
                else:
                    result = self.registry.execute(name, args)
        else:
            result = self.registry.execute(name, args)

        if self.on_tool_event:
            self.on_tool_event(name, args, result)
        return result

    def handle_message(self, user_text: str) -> str:
        text = user_text.strip()
        if not text:
            return ""

        # 1. Fast-path deterministic command routing (instant response, zero LLM delay)
        fast = self.registry.match_fast_path(text) or self.registry.match_multi_step_ui(text)
        if fast is not None:
            tool_name, args = fast
            if self.on_status:
                self.on_status("acting")
            result = self._execute_with_confirmation(tool_name, args)
            # Record genuine tool_calls/tool messages so the local model learns to call tools instead of mimicking text
            self.history.append({"role": "user", "content": text})
            self.history.append(
                {
                    "role": "assistant",
                    "content": "",
                    "tool_calls": [{"function": {"name": tool_name, "arguments": args}}],
                }
            )
            self.history.append({"role": "tool", "content": result})
            self.history.append({"role": "assistant", "content": result})
            self._gemini_history.append({"role": "user", "parts": [{"text": text}]})
            self._gemini_history.append({"role": "model", "parts": [{"text": result}]})
            self._trim_history()
            return result

        # 2. Hybrid Gemini API path (when selected and API key is configured)
        use_gemini = (self.config.ai_provider or "gemini").lower() == "gemini" and bool(
            resolve_gemini_key(self.config.gemini_api_key)
        )
        if use_gemini:
            return self._handle_with_gemini(text)

        # 3. Local Ollama fallback / offline path
        self.history.append({"role": "user", "content": text})
        self._trim_history()

        messages: List[Dict[str, Any]] = [
            {"role": "system", "content": self._system_prompt()},
            *self.history,
        ]
        tools = self.registry.ollama_schemas()
        executed_any_tool = False
        retried_hallucination = False

        try:
            final_reply = ""
            for _ in range(self.config.max_tool_steps + 1):
                if self.on_status:
                    self.on_status("thinking")
                resp = self.client.chat(
                    model=self.config.ollama_model,
                    messages=messages,
                    tools=tools,
                    temperature=min(0.2, float(self.config.temperature)),
                )
                msg = resp.get("message", {}) or {}
                content = (msg.get("content") or "").strip()
                tool_calls = msg.get("tool_calls") or []

                if not tool_calls:
                    # Guardrail: catch 3B models claiming they did an action without calling a tool
                    if (
                        not executed_any_tool
                        and not retried_hallucination
                        and _HALLUCINATED_ACTION_RE.search(content)
                    ):
                        retried_hallucination = True
                        messages.append({"role": "assistant", "content": content})
                        messages.append(
                            {
                                "role": "system",
                                "content": (
                                    "Correction: You did NOT call any tool in this turn, so nothing happened. "
                                    "If the user asked to perform an action, emit the proper tool call right now. "
                                    "Otherwise, respond honestly without claiming an action was performed."
                                ),
                            }
                        )
                        continue

                    final_reply = content or "Done."
                    messages.append({"role": "assistant", "content": final_reply})
                    self.history.append({"role": "assistant", "content": final_reply})
                    self._trim_history()
                    return final_reply

                # Record assistant tool call turn and execute each requested tool
                executed_any_tool = True
                messages.append(msg)
                self.history.append(msg)
                if self.on_status:
                    self.on_status("acting")

                tool_results: List[str] = []
                for call in tool_calls:
                    fn = call.get("function") or {}
                    name = str(fn.get("name", "")).strip()
                    raw_args = fn.get("arguments") or {}
                    if isinstance(raw_args, str):
                        try:
                            args = json.loads(raw_args)
                        except json.JSONDecodeError:
                            args = {}
                    else:
                        args = dict(raw_args)

                    result = self._execute_with_confirmation(name, args)
                    tool_results.append(result)
                    tool_msg = {"role": "tool", "content": result}
                    messages.append(tool_msg)
                    self.history.append(tool_msg)

                # If user cancelled any confirmation, reply honestly right away (never let LLM pretend it succeeded)
                if any("cancelled by user" in r.lower() for r in tool_results):
                    cancel_reply = "Cancelled."
                    self.history.append({"role": "assistant", "content": cancel_reply})
                    self._trim_history()
                    return cancel_reply

                final_reply = " ".join(tool_results)

            # Fallback if max tool steps hit
            self.history.append({"role": "assistant", "content": final_reply or "Done."})
            self._trim_history()
            return final_reply or "Done."

        except OllamaError as exc:
            err_msg = str(exc)
            # Remove unanswered user turn so history stays clean
            if self.history and self.history[-1].get("role") == "user":
                self.history.pop()
            return err_msg

    def _handle_with_gemini(self, text: str) -> str:
        self._gemini_history.append({"role": "user", "parts": [{"text": text}]})
        self._trim_history()
        contents = list(self._gemini_history)
        gem_tools = ollama_tools_to_gemini(self.registry.ollama_schemas())
        sys_prompt = self._system_prompt()

        try:
            final_reply = ""
            for _ in range(self.config.max_tool_steps + 2):
                if self.on_status:
                    self.on_status("thinking")
                resp = self.gemini.generate(
                    contents=contents,
                    system_prompt=sys_prompt,
                    tools=gem_tools,
                    temperature=min(0.3, float(self.config.temperature)),
                )
                candidates = resp.get("candidates") or []
                if not candidates:
                    final_reply = "I didn't get a response from Gemini."
                    break

                model_content = candidates[0].get("content") or {"role": "model", "parts": []}
                parts = model_content.get("parts") or []
                fn_calls = [p["functionCall"] for p in parts if "functionCall" in p]
                text_parts = [str(p.get("text", "")) for p in parts if "text" in p]

                if not fn_calls:
                    final_reply = "".join(text_parts).strip() or "Done."
                    self._gemini_history.append({"role": "model", "parts": [{"text": final_reply}]})
                    self._trim_history()
                    return final_reply

                contents.append(model_content)
                if self.on_status:
                    self.on_status("acting")

                response_parts: List[Dict[str, Any]] = []
                tool_results: List[str] = []
                for fc in fn_calls:
                    name = str(fc.get("name", "")).strip()
                    args = dict(fc.get("args") or {})
                    result = self._execute_with_confirmation(name, args)
                    tool_results.append(result)
                    response_parts.append(
                        {"functionResponse": {"name": name, "response": {"result": result}}}
                    )

                contents.append({"role": "user", "parts": response_parts})
                if any("cancelled by user" in r.lower() for r in tool_results):
                    cancel_reply = "Cancelled."
                    self._gemini_history.append({"role": "model", "parts": [{"text": cancel_reply}]})
                    self._trim_history()
                    return cancel_reply
                final_reply = " ".join(tool_results)

            self._gemini_history.append({"role": "model", "parts": [{"text": final_reply or "Done."}]})
            self._trim_history()
            return final_reply or "Done."
        except GeminiError as exc:
            if self._gemini_history and self._gemini_history[-1].get("role") == "user":
                self._gemini_history.pop()
            # Automatic seamless fallback to local Ollama if Gemini is unreachable / rate-limited
            err_text = str(exc)
            if any(k in err_text.lower() for k in ("could not reach", "rate limit", "timeout", "503", "502")):
                if self.client.is_running(timeout=1.0):
                    return self._handle_with_ollama(text)
            return err_text

    def _handle_with_ollama(self, text: str) -> str:
        self.history.append({"role": "user", "content": text})
        self._trim_history()
        messages: List[Dict[str, Any]] = [
            {"role": "system", "content": self._system_prompt()},
            *self.history,
        ]
        tools = self.registry.ollama_schemas()
        try:
            resp = self.client.chat(
                model=self.config.ollama_model,
                messages=messages,
                tools=tools,
                temperature=min(0.2, float(self.config.temperature)),
            )
            msg = resp.get("message", {}) or {}
            tool_calls = msg.get("tool_calls") or []
            if not tool_calls:
                reply = (msg.get("content") or "Done.").strip()
                self.history.append({"role": "assistant", "content": reply})
                self._trim_history()
                return reply
            results = []
            for call in tool_calls:
                fn = call.get("function") or {}
                name = str(fn.get("name", "")).strip()
                args = dict(fn.get("arguments") or {}) if isinstance(fn.get("arguments"), dict) else {}
                results.append(self._execute_with_confirmation(name, args))
            reply = " ".join(results)
            self.history.append({"role": "assistant", "content": reply})
            self._trim_history()
            return reply
        except OllamaError as exc:
            if self.history and self.history[-1].get("role") == "user":
                self.history.pop()
            return str(exc)

    def _trim_history(self) -> None:
        max_len = max(8, int(self.config.max_history_messages))
        if len(self.history) > max_len:
            trimmed = self.history[-max_len:]
            # Ensure history never starts with an orphaned tool/assistant message after trimming
            while trimmed and trimmed[0].get("role") != "user":
                trimmed = trimmed[1:]
            self.history = trimmed
        if len(self._gemini_history) > max_len:
            gt = self._gemini_history[-max_len:]
            while gt and (gt[0].get("role") != "user" or any("functionResponse" in p for p in gt[0].get("parts", []))):
                gt = gt[1:]
            self._gemini_history = gt
