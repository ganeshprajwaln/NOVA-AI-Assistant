from __future__ import annotations

import threading
from typing import List

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSlider,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from jarvis.config import JarvisConfig
from jarvis.core.gemini_client import GeminiClient, resolve_gemini_key
from jarvis.core.ollama_client import OllamaClient
from jarvis.core.startup import is_startup_enabled, set_startup_enabled
from jarvis.voice.tts import TextToSpeech, list_piper_voices, list_system_voices


class SettingsDialog(QDialog):
    pull_progress = Signal(str, float)
    pull_finished = Signal(bool, str)

    def __init__(self, config: JarvisConfig, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.config = config
        self._voices = list_system_voices()
        self.setWindowTitle("NOVA Settings")
        self.setModal(True)
        self.resize(540, 580)
        self.setStyleSheet(
            """
            QDialog {
                background-color: #0b1220;
                color: #e2e8f0;
            }
            QTabWidget::pane {
                border: 1px solid #1e293b;
                border-radius: 10px;
                background-color: #0f172a;
                padding: 8px;
            }
            QTabBar::tab {
                background-color: #0b1220;
                color: #94a3b8;
                padding: 8px 16px;
                border-top-left-radius: 8px;
                border-top-right-radius: 8px;
                margin-right: 4px;
                font-weight: 600;
            }
            QTabBar::tab:selected {
                background-color: #0f172a;
                color: #22d3ee;
                border: 1px solid #1e293b;
                border-bottom: none;
            }
            QLabel { color: #cbd5e1; font-size: 13px; }
            QLineEdit, QComboBox {
                background-color: #0b1220;
                color: #f8fafc;
                border: 1px solid #334155;
                border-radius: 6px;
                padding: 6px 10px;
                font-size: 13px;
            }
            QLineEdit:focus, QComboBox:focus { border-color: #22d3ee; }
            QCheckBox { color: #e2e8f0; font-size: 13px; spacing: 8px; }
            QPushButton {
                background-color: #1e293b;
                color: #e2e8f0;
                border: 1px solid #334155;
                border-radius: 8px;
                padding: 7px 14px;
                font-weight: 600;
            }
            QPushButton:hover { background-color: #334155; }
            QPushButton#SaveBtn {
                background-color: #0891b2;
                border: none;
                color: white;
            }
            QPushButton#SaveBtn:hover { background-color: #06b6d4; }
            QProgressBar {
                background-color: #1e293b;
                border: none;
                border-radius: 4px;
                height: 8px;
            }
            QProgressBar::chunk {
                background-color: #22d3ee;
                border-radius: 4px;
            }
            """
        )

        self.pull_progress.connect(self._on_pull_progress)
        self.pull_finished.connect(self._on_pull_finished)

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(12)

        tabs = QTabWidget()
        tabs.addTab(self._build_ai_tab(), "AI Brain")
        tabs.addTab(self._build_voice_tab(), "Voice && Wake Word")
        tabs.addTab(self._build_system_tab(), "Behavior && Safety")
        tabs.addTab(self._build_integrations_tab(), "Integrations")
        root.addWidget(tabs)

        bottom = QHBoxLayout()
        bottom.addStretch()
        cancel_btn = QPushButton("Cancel")
        cancel_btn.clicked.connect(self.reject)
        save_btn = QPushButton("Save Settings")
        save_btn.setObjectName("SaveBtn")
        save_btn.clicked.connect(self._save_and_accept)
        bottom.addWidget(cancel_btn)
        bottom.addWidget(save_btn)
        root.addLayout(bottom)

        self._refresh_models()

    def _build_ai_tab(self) -> QWidget:
        w = QWidget()
        form = QFormLayout(w)
        form.setSpacing(10)

        self.provider_combo = QComboBox()
        self.provider_combo.addItem("Gemini API (Hybrid Smart Brain — Recommended)", "gemini")
        self.provider_combo.addItem("Ollama (100% Offline Local)", "ollama")
        self.provider_combo.setCurrentIndex(0 if (self.config.ai_provider or "gemini") == "gemini" else 1)
        form.addRow("AI Brain:", self.provider_combo)

        key_row = QHBoxLayout()
        self.gemini_key_edit = QLineEdit(self.config.gemini_api_key)
        self.gemini_key_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.gemini_key_edit.setPlaceholderText("Paste Gemini API key (aistudio.google.com/apikey)")
        self.test_gem_btn = QPushButton("Test Key")
        self.test_gem_btn.clicked.connect(self._test_gemini_key)
        key_row.addWidget(self.gemini_key_edit, 1)
        key_row.addWidget(self.test_gem_btn)
        form.addRow("Gemini Key:", key_row)

        self.gemini_model_combo = QComboBox()
        self.gemini_model_combo.setEditable(True)
        for gm in (
            "gemini-3.5-flash-lite",
            "gemini-3.5-flash",
            "gemini-3.5-pro",
            "gemini-flash-latest",
            self.config.gemini_model,
        ):
            if gm and self.gemini_model_combo.findText(gm) < 0:
                self.gemini_model_combo.addItem(gm)
        self.gemini_model_combo.setCurrentText(self.config.gemini_model)
        form.addRow("Gemini Model:", self.gemini_model_combo)

        self.agent_model_combo = QComboBox()
        self.agent_model_combo.setEditable(True)
        for am in ("gemini-3.5-flash", "gemini-3.5-flash-lite", "gemini-pro-latest", self.config.gemini_agent_model):
            if am and self.agent_model_combo.findText(am) < 0:
                self.agent_model_combo.addItem(am)
        self.agent_model_combo.setCurrentText(self.config.gemini_agent_model)
        form.addRow("Agent Planner:", self.agent_model_combo)

        self.host_edit = QLineEdit(self.config.ollama_host)
        form.addRow("Ollama Host:", self.host_edit)

        model_row = QHBoxLayout()
        self.model_combo = QComboBox()
        self.model_combo.setEditable(True)
        self.model_combo.setCurrentText(self.config.ollama_model)
        self.refresh_btn = QPushButton("Refresh")
        self.refresh_btn.clicked.connect(self._refresh_models)
        model_row.addWidget(self.model_combo, 1)
        model_row.addWidget(self.refresh_btn)
        form.addRow("Model:", model_row)

        tip = QLabel(
            "Recommended for RTX 3050 (6 GB VRAM): <b>qwen2.5:3b</b> (fast & accurate tool-calling) or <b>llama3.2:3b</b>."
        )
        tip.setWordWrap(True)
        tip.setStyleSheet("color: #94a3b8; font-size: 12px;")
        form.addRow("", tip)

        pull_row = QHBoxLayout()
        self.pull_btn = QPushButton("Download / Pull Selected Model")
        self.pull_btn.clicked.connect(self._start_pull)
        pull_row.addWidget(self.pull_btn)
        pull_row.addStretch()
        form.addRow("", pull_row)

        self.pull_status = QLabel("")
        self.pull_status.setStyleSheet("color: #38bdf8; font-size: 12px;")
        form.addRow("", self.pull_status)

        self.pull_bar = QProgressBar()
        self.pull_bar.setRange(0, 100)
        self.pull_bar.setTextVisible(False)
        self.pull_bar.setVisible(False)
        form.addRow("", self.pull_bar)

        self.user_title_edit = QLineEdit(self.config.user_title)
        form.addRow("Address me as:", self.user_title_edit)

        self.vision_combo = QComboBox()
        self.vision_combo.setEditable(True)
        for vm in ("qwen2.5vl:3b", "moondream", self.config.vision_model):
            if vm and self.vision_combo.findText(vm) < 0:
                self.vision_combo.addItem(vm)
        self.vision_combo.setCurrentText(self.config.vision_model)
        form.addRow("Vision Model:", self.vision_combo)

        vision_tip = QLabel("For screen vision, pull <b>qwen2.5vl:3b</b> (best UI/error reading) or <b>moondream</b> (smaller/faster).")
        vision_tip.setWordWrap(True)
        vision_tip.setStyleSheet("color: #94a3b8; font-size: 11px;")
        form.addRow("", vision_tip)

        return w

    def _build_voice_tab(self) -> QWidget:
        w = QWidget()
        form = QFormLayout(w)
        form.setSpacing(12)

        self.tts_check = QCheckBox("Enable spoken replies")
        self.tts_check.setChecked(self.config.tts_enabled)
        form.addRow("", self.tts_check)

        self.engine_combo = QComboBox()
        self.engine_combo.addItem("Neural Offline (Piper — natural)", "piper")
        self.engine_combo.addItem("Windows Built-in (SAPI5)", "sapi5")
        self.engine_combo.setCurrentIndex(0 if self.config.tts_engine == "piper" else 1)
        form.addRow("Voice Engine:", self.engine_combo)

        piper_row = QHBoxLayout()
        self.piper_combo = QComboBox()
        piper_voices = list_piper_voices()
        sel_p = 0
        for idx, pv in enumerate(piper_voices):
            self.piper_combo.addItem(pv["name"], pv["id"])
            if pv["id"] == self.config.piper_voice:
                sel_p = idx
        if not piper_voices:
            self.piper_combo.addItem("British Male — Alan", "en_GB-alan-medium")
        self.piper_combo.setCurrentIndex(sel_p)
        preview_btn = QPushButton("Preview")
        preview_btn.clicked.connect(self._preview_voice)
        piper_row.addWidget(self.piper_combo, 1)
        piper_row.addWidget(preview_btn)
        form.addRow("Neural Voice:", piper_row)

        self.voice_combo = QComboBox()
        self.voice_combo.addItem("System Default", "")
        selected_idx = 0
        for idx, v in enumerate(self._voices, start=1):
            self.voice_combo.addItem(v["name"], v["id"])
            if v["id"] == self.config.tts_voice_id:
                selected_idx = idx
        self.voice_combo.setCurrentIndex(selected_idx)
        form.addRow("Voice:", self.voice_combo)

        self.rate_slider = QSlider(Qt.Orientation.Horizontal)
        self.rate_slider.setRange(120, 260)
        self.rate_slider.setValue(int(self.config.tts_rate))
        self.rate_val = QLabel(f"{self.config.tts_rate} wpm")
        self.rate_slider.valueChanged.connect(lambda v: self.rate_val.setText(f"{v} wpm"))
        rate_row = QHBoxLayout()
        rate_row.addWidget(self.rate_slider, 1)
        rate_row.addWidget(self.rate_val)
        form.addRow("Speech Rate:", rate_row)

        self.stt_combo = QComboBox()
        for size in ("tiny.en", "base.en", "small.en"):
            self.stt_combo.addItem(size, size)
        self.stt_combo.setCurrentText(self.config.stt_model_size)
        form.addRow("Whisper STT Size:", self.stt_combo)

        self.wake_check = QCheckBox("Enable continuous custom wake word")
        self.wake_check.setChecked(self.config.wake_word_enabled)
        form.addRow("", self.wake_check)

        self.follow_up_check = QCheckBox("Keep listening briefly for follow-up questions")
        self.follow_up_check.setChecked(self.config.follow_up_enabled)
        form.addRow("", self.follow_up_check)

        self.wake_phrase_edit = QLineEdit(self.config.wake_word_phrase)
        self.wake_phrase_edit.setPlaceholderText("e.g. nova")
        form.addRow("Wake Word:", self.wake_phrase_edit)

        self.wake_slider = QSlider(Qt.Orientation.Horizontal)
        self.wake_slider.setRange(20, 85)
        self.wake_slider.setValue(int(self.config.wake_word_threshold * 100))
        self.wake_val = QLabel(f"{self.wake_slider.value()}%")
        self.wake_slider.valueChanged.connect(lambda v: self.wake_val.setText(f"{v}%"))
        wake_row = QHBoxLayout()
        wake_row.addWidget(self.wake_slider, 1)
        wake_row.addWidget(self.wake_val)
        form.addRow("Wake Threshold:", wake_row)

        return w

    def _build_system_tab(self) -> QWidget:
        w = QWidget()
        form = QFormLayout(w)
        form.setSpacing(12)

        self.hotkey_edit = QLineEdit(self.config.global_hotkey)
        form.addRow("Global Hotkey:", self.hotkey_edit)

        self.ptt_check = QCheckBox("Hold-to-talk (hold key to speak, release to send instantly)")
        self.ptt_check.setChecked(self.config.ptt_enabled)
        form.addRow("", self.ptt_check)

        self.ptt_combo = QComboBox()
        for label, code in (
            ("Right Alt", "ralt"),
            ("Right Ctrl", "rctrl"),
            ("F8", "f8"),
            ("F9", "f9"),
            ("F10", "f10"),
        ):
            self.ptt_combo.addItem(label, code)
        idx = self.ptt_combo.findData(self.config.ptt_key)
        self.ptt_combo.setCurrentIndex(max(0, idx))
        form.addRow("Push-to-Talk Key:", self.ptt_combo)

        self.fast_path_check = QCheckBox("Instant fast-path for simple commands (lock, mute, volume, apps)")
        self.fast_path_check.setChecked(self.config.fast_path_enabled)
        form.addRow("", self.fast_path_check)

        self.confirm_check = QCheckBox("Ask before destructive actions (shutdown, restart, empty bin, close app)")
        self.confirm_check.setChecked(self.config.confirm_destructive_actions)
        form.addRow("", self.confirm_check)

        self.confirm_voice_check = QCheckBox("Ask for confirmation aloud and listen for 'Yes' / 'No'")
        self.confirm_voice_check.setChecked(self.config.confirm_by_voice)
        form.addRow("", self.confirm_voice_check)

        self.tray_close_check = QCheckBox("Minimize to system tray when closing window")
        self.tray_close_check.setChecked(self.config.minimize_to_tray_on_close)
        form.addRow("", self.tray_close_check)

        self.start_min_check = QCheckBox("Start minimized in the background tray")
        self.start_min_check.setChecked(self.config.start_minimized_to_tray)
        form.addRow("", self.start_min_check)

        self.startup_check = QCheckBox("Launch N.O.V.A. automatically when Windows starts")
        self.startup_check.setChecked(is_startup_enabled())
        form.addRow("", self.startup_check)

        self.notify_check = QCheckBox("Show tray notifications when hidden")
        self.notify_check.setChecked(self.config.show_notifications)
        form.addRow("", self.notify_check)

        self.proactive_check = QCheckBox("Proactive PC health alerts (high CPU/RAM, low disk/battery)")
        self.proactive_check.setChecked(self.config.proactive_alerts_enabled)
        form.addRow("", self.proactive_check)

        self.subtitle_check = QCheckBox("Show auto-fading subtitle pill on HUD overlay")
        self.subtitle_check.setChecked(self.config.subtitle_overlay_enabled)
        form.addRow("", self.subtitle_check)

        self.clip_hist_check = QCheckBox("Remember clipboard history for AI actions & quick paste")
        self.clip_hist_check.setChecked(self.config.clipboard_history_enabled)
        form.addRow("", self.clip_hist_check)

        self.triggers_check = QCheckBox("Enable automatic app/game launch & close triggers")
        self.triggers_check.setChecked(self.config.app_triggers_enabled)
        form.addRow("", self.triggers_check)

        self.notif_reader_check = QCheckBox("Read new Windows toast notifications aloud")
        self.notif_reader_check.setChecked(self.config.notification_reader_enabled)
        form.addRow("", self.notif_reader_check)

        self.voice_lock_check = QCheckBox("Voice lock (only wake for your enrolled voiceprint)")
        self.voice_lock_check.setChecked(self.config.speaker_lock_enabled)
        form.addRow("", self.voice_lock_check)

        self.auto_update_check = QCheckBox("Check GitHub Releases for updates on startup")
        self.auto_update_check.setChecked(self.config.auto_check_updates)
        form.addRow("", self.auto_update_check)

        self.duck_check = QCheckBox("Auto-duck background media volume while N.O.V.A. speaks")
        self.duck_check.setChecked(self.config.auto_duck_audio)
        form.addRow("", self.duck_check)

        self.screentime_check = QCheckBox("Track local screen-time & app usage (100% private SQLite)")
        self.screentime_check.setChecked(self.config.screen_time_enabled)
        form.addRow("", self.screentime_check)

        self.winmem_check = QCheckBox("Log recent window titles locally (skips private/password apps)")
        self.winmem_check.setChecked(self.config.window_memory_enabled)
        form.addRow("", self.winmem_check)

        self.ocr_mem_check = QCheckBox("Also index offline Windows OCR text in screen memory")
        self.ocr_mem_check.setChecked(self.config.window_memory_ocr_enabled)
        form.addRow("", self.ocr_mem_check)

        return w

    def _test_gemini_key(self) -> None:
        key = resolve_gemini_key(self.gemini_key_edit.text())
        model = self.gemini_model_combo.currentText().strip() or "gemini-3.5-flash-lite"
        if not key:
            QMessageBox.information(
                self,
                "Gemini API Key",
                "Get a free API key at https://aistudio.google.com/apikey and paste it here.",
            )
            return
        try:
            gc = GeminiClient(key, model)
            reply = gc.test_connection()
            # Populate live models from Google and keep the working auto-selected model
            try:
                available = gc.list_models()
            except Exception:
                available = []
            if available:
                self.gemini_model_combo.clear()
                for m in available:
                    self.gemini_model_combo.addItem(m)
            if self.gemini_model_combo.findText(gc.model) < 0:
                self.gemini_model_combo.addItem(gc.model)
            self.gemini_model_combo.setCurrentText(gc.model)
            self.pull_status.setText(f"Gemini connected ({gc.model}): {reply}")
        except Exception as exc:
            QMessageBox.warning(self, "Gemini Test Failed", str(exc))

    def _build_integrations_tab(self) -> QWidget:
        w = QWidget()
        form = QFormLayout(w)
        form.setSpacing(12)

        note = QLabel(
            "Optional local-only integrations (stored in your local config.json, never sent anywhere except Google)."
        )
        note.setWordWrap(True)
        note.setStyleSheet("color: #94a3b8; font-size: 11px;")
        form.addRow("", note)

        self.gmail_edit = QLineEdit(self.config.gmail_address)
        self.gmail_edit.setPlaceholderText("you@gmail.com")
        form.addRow("Gmail Address:", self.gmail_edit)

        self.gmail_pw_edit = QLineEdit(self.config.gmail_app_password)
        self.gmail_pw_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.gmail_pw_edit.setPlaceholderText("16-char Google App Password (read-only inbox check)")
        form.addRow("Gmail App Password:", self.gmail_pw_edit)

        self.ics_edit = QLineEdit(self.config.calendar_ics_url)
        self.ics_edit.setPlaceholderText("https://calendar.google.com/calendar/ical/.../basic.ics")
        form.addRow("Calendar .ics URL:", self.ics_edit)

        self.ha_url_edit = QLineEdit(self.config.home_assistant_url)
        self.ha_url_edit.setPlaceholderText("http://homeassistant.local:8123")
        form.addRow("Home Assistant URL:", self.ha_url_edit)

        self.ha_token_edit = QLineEdit(self.config.home_assistant_token)
        self.ha_token_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.ha_token_edit.setPlaceholderText("Long-Lived Access Token")
        form.addRow("Home Assistant Token:", self.ha_token_edit)
        return w

    def _refresh_models(self) -> None:
        current = self.model_combo.currentText().strip() or self.config.ollama_model
        client = OllamaClient(self.host_edit.text().strip() or self.config.ollama_host)
        models: List[str] = []
        try:
            models = client.list_models(timeout=1.5)
            self.pull_status.setText(f"Connected — {len(models)} installed model(s).")
        except Exception:
            self.pull_status.setText("Ollama not reachable right now. Start Ollama to list/pull models.")

        self.model_combo.clear()
        seen = set()
        for m in models + ["qwen2.5:7b", "qwen2.5:3b", "llama3.2:3b", current]:
            if m and m not in seen:
                self.model_combo.addItem(m)
                seen.add(m)
        self.model_combo.setCurrentText(current)

    def _start_pull(self) -> None:
        model = self.model_combo.currentText().strip()
        if not model:
            return
        host = self.host_edit.text().strip() or self.config.ollama_host
        self.pull_btn.setEnabled(False)
        self.pull_bar.setVisible(True)
        self.pull_bar.setValue(0)
        self.pull_status.setText(f"Starting download of {model}...")

        def _worker() -> None:
            try:
                client = OllamaClient(host)
                client.pull_model(
                    model,
                    on_progress=lambda status, pct: self.pull_progress.emit(
                        status, pct if pct is not None else -1.0
                    ),
                )
                self.pull_finished.emit(True, f"Model '{model}' is ready.")
            except Exception as exc:
                self.pull_finished.emit(False, str(exc))

        threading.Thread(target=_worker, daemon=True).start()

    def _on_pull_progress(self, status: str, pct: float) -> None:
        if pct >= 0:
            self.pull_bar.setValue(int(pct))
            self.pull_status.setText(f"{status} ({pct:.0f}%)")
        else:
            self.pull_status.setText(status)

    def _on_pull_finished(self, ok: bool, msg: str) -> None:
        self.pull_btn.setEnabled(True)
        self.pull_bar.setValue(100 if ok else 0)
        self.pull_status.setText(msg)
        if ok:
            self._refresh_models()
        else:
            QMessageBox.warning(self, "Ollama Pull Failed", msg)

    def _preview_voice(self) -> None:
        from dataclasses import replace

        temp_cfg = replace(
            self.config,
            tts_enabled=True,
            tts_engine=str(self.engine_combo.currentData() or "piper"),
            piper_voice=str(self.piper_combo.currentData() or "en_GB-alan-medium"),
            tts_voice_id=str(self.voice_combo.currentData() or ""),
            tts_rate=int(self.rate_slider.value()),
        )
        tts = TextToSpeech(temp_cfg)
        tts.speak(f"At your service, {self.user_title_edit.text().strip() or 'sir'}. All systems are online.")

    def _save_and_accept(self) -> None:
        self.config.ai_provider = str(self.provider_combo.currentData() or "gemini")
        self.config.gemini_api_key = self.gemini_key_edit.text().strip()
        self.config.gemini_model = self.gemini_model_combo.currentText().strip() or "gemini-3.5-flash-lite"
        self.config.gemini_agent_model = self.agent_model_combo.currentText().strip() or "gemini-3.5-flash"
        self.config.ollama_host = self.host_edit.text().strip() or "http://127.0.0.1:11434"
        self.config.ollama_model = self.model_combo.currentText().strip() or "qwen2.5:3b"
        self.config.vision_model = self.vision_combo.currentText().strip() or "qwen2.5vl:3b"
        self.config.user_title = self.user_title_edit.text().strip() or "sir"
        self.config.tts_enabled = self.tts_check.isChecked()
        self.config.tts_engine = str(self.engine_combo.currentData() or "piper")
        self.config.piper_voice = str(self.piper_combo.currentData() or "en_GB-alan-medium")
        self.config.tts_voice_id = str(self.voice_combo.currentData() or "")
        self.config.tts_rate = int(self.rate_slider.value())
        self.config.stt_model_size = self.stt_combo.currentText()
        self.config.wake_word_enabled = self.wake_check.isChecked()
        self.config.wake_word_phrase = self.wake_phrase_edit.text().strip().lower() or "nova"
        self.config.wake_word_threshold = self.wake_slider.value() / 100.0
        self.config.follow_up_enabled = self.follow_up_check.isChecked()
        self.config.global_hotkey = self.hotkey_edit.text().strip().lower() or "ctrl+space"
        self.config.ptt_enabled = self.ptt_check.isChecked()
        self.config.ptt_key = str(self.ptt_combo.currentData() or "ralt")
        self.config.gmail_address = self.gmail_edit.text().strip()
        self.config.gmail_app_password = self.gmail_pw_edit.text().strip()
        self.config.calendar_ics_url = self.ics_edit.text().strip()
        self.config.home_assistant_url = self.ha_url_edit.text().strip()
        self.config.home_assistant_token = self.ha_token_edit.text().strip()
        self.config.fast_path_enabled = self.fast_path_check.isChecked()
        self.config.confirm_destructive_actions = self.confirm_check.isChecked()
        self.config.confirm_by_voice = self.confirm_voice_check.isChecked()
        self.config.minimize_to_tray_on_close = self.tray_close_check.isChecked()
        self.config.start_minimized_to_tray = self.start_min_check.isChecked()
        self.config.launch_on_windows_startup = self.startup_check.isChecked()
        set_startup_enabled(self.config.launch_on_windows_startup)
        self.config.show_notifications = self.notify_check.isChecked()
        self.config.proactive_alerts_enabled = self.proactive_check.isChecked()
        self.config.subtitle_overlay_enabled = self.subtitle_check.isChecked()
        self.config.clipboard_history_enabled = self.clip_hist_check.isChecked()
        self.config.app_triggers_enabled = self.triggers_check.isChecked()
        self.config.notification_reader_enabled = self.notif_reader_check.isChecked()
        self.config.speaker_lock_enabled = self.voice_lock_check.isChecked()
        self.config.auto_check_updates = self.auto_update_check.isChecked()
        self.config.auto_duck_audio = self.duck_check.isChecked()
        self.config.screen_time_enabled = self.screentime_check.isChecked()
        self.config.window_memory_enabled = self.winmem_check.isChecked()
        self.config.window_memory_ocr_enabled = self.ocr_mem_check.isChecked()
        self.config.save()
        self.accept()
