from __future__ import annotations

import html
import threading
from datetime import datetime
from typing import Dict

from PySide6.QtCore import QPoint, QPointF, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QColor, QIcon, QPainter, QPen, QPixmap, QRadialGradient
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSystemTrayIcon,
    QVBoxLayout,
    QWidget,
)

from jarvis.config import APP_DIR, JarvisConfig
from jarvis.core import updater
from jarvis.core.agent import JarvisAgent
from jarvis.core.phone_remote import PhoneRemoteServer
from jarvis.core.gemini_client import resolve_gemini_key
from jarvis.core.hotkeys import GlobalHotkeyListener
from jarvis.core.live_voice import BargeInMonitor
from jarvis.core.ollama_client import OllamaClient
from jarvis.core.proactive import ProactiveMonitor
from jarvis.core.ptt import PushToTalkListener
from jarvis.state import AssistantState
from jarvis.tools.app_triggers import AppTriggerManager
from jarvis.tools.automations import AutomationManager
from jarvis.tools.clipboard import ClipboardHistoryManager
from jarvis.tools.jarvis_extras import MemoryManager
from jarvis.tools.meeting_notes import MeetingRecorder
from jarvis.tools.notifications import NotificationWatcher
from jarvis.tools.now_playing import AudioDucker, get_now_playing_data
from jarvis.tools.plugin_loader import PluginManager
from jarvis.tools.productivity import ProductivityManager
from jarvis.tools.routines import RoutineManager
from jarvis.tools.screen_time import ScreenTimeTracker
from jarvis.tools.screen_watch import ScreenWatcher
from jarvis.tools.second_brain import SecondBrain
from jarvis.tools.shield_mode import ShieldModeManager
from jarvis.tools.shortcuts import ShortcutManager
from jarvis.tools.system_ctrl import get_system_status_data
from jarvis.tools.teach_routine import RoutineTeacher
from jarvis.tools.vision import inspect_image_bytes
from jarvis.tools.window_memory import WindowMemoryTracker
from jarvis.ui.command_bar import QuickCommandBar
from jarvis.ui.confirm_dialog import ConfirmActionDialog
from jarvis.ui.dashboard_dialog import DashboardDialog
from jarvis.ui.hud_overlay import StarkHudOverlay
from jarvis.ui.mini_orb import MiniOrbOverlay
from jarvis.ui.orb import ArcOrbWidget
from jarvis.ui.region_snipper import RegionSnipper
from jarvis.ui.settings_dialog import SettingsDialog
from jarvis.ui.telemetry import TelemetryPanel
from jarvis.ui.timer_overlay import TimerOverlay
from jarvis.voice.ambience import AmbiencePlayer
from jarvis.voice.chimes import play_alert_chime, play_wake_chime
from jarvis.voice.speaker_lock import SpeakerLock
from jarvis.voice.stt import SpeechToText
from jarvis.voice.tts import TextToSpeech
from jarvis.voice.wake_word import WakeWordListener


def build_tray_icon() -> QIcon:
    ico_path = APP_DIR / "assets" / "nova.ico"
    if ico_path.exists():
        return QIcon(str(ico_path))
    size = 64
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)

    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#040b16"))
    p.drawEllipse(2, 2, size - 4, size - 4)

    p.setPen(QPen(QColor("#00e5ff"), 4.2))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawEllipse(9, 9, size - 18, size - 18)

    grad = QRadialGradient(QPointF(size / 2, size / 2), 18)
    grad.setColorAt(0.0, QColor("#e8fdff"))
    grad.setColorAt(0.48, QColor("#00e5ff"))
    grad.setColorAt(1.0, QColor(0, 180, 255, 0))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(grad)
    p.drawEllipse(QPointF(size / 2, size / 2), 16, 16)
    p.end()
    return QIcon(pm)


class _HoloCanvas(QWidget):
    """Stark-style obsidian holographic backdrop with subtle scan grid & corner reticles."""

    def paintEvent(self, event) -> None:  # type: ignore[override]
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()

        # Deep TRON obsidian backdrop with perspective horizon glow
        bg = QRadialGradient(QPointF(w * 0.24, h * 0.40), max(w, h) * 0.90)
        bg.setColorAt(0.0, QColor("#071e38"))
        bg.setColorAt(0.45, QColor("#040f20"))
        bg.setColorAt(1.0, QColor("#02050c"))
        p.fillRect(self.rect(), bg)

        # Crisp TRON neon circuit grid
        grid_pen = QPen(QColor(0, 240, 255, 19), 1)
        p.setPen(grid_pen)
        step = 34
        for x in range(0, w, step):
            p.drawLine(x, 0, x, h)
        for y in range(0, h, step):
            p.drawLine(0, y, w, y)

        # Subtle TRON bottom perspective lines radiating toward lower center
        horiz_y = int(h * 0.72)
        p.setPen(QPen(QColor(0, 240, 255, 22), 1))
        p.drawLine(0, horiz_y, w, horiz_y)
        for i in range(-6, 7):
            p.drawLine(QPointF(w / 2.0 + i * 28, horiz_y), QPointF(w / 2.0 + i * 165, h))

        # Subtle CRT scanline sheen
        scan_pen = QPen(QColor(0, 240, 255, 6), 1)
        p.setPen(scan_pen)
        for y in range(0, h, 4):
            p.drawLine(0, y, w, y)

        # Outer double-stroke TRON neon border
        p.setPen(QPen(QColor(0, 240, 255, 145), 1.5))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(1, 1, w - 2, h - 2, 10, 10)
        p.setPen(QPen(QColor(0, 240, 255, 40), 1.0))
        p.drawRoundedRect(5, 5, w - 10, h - 10, 8, 8)

        # Corner HUD reticle brackets
        p.setPen(QPen(QColor(0, 229, 255, 220), 2.2))
        l = 18
        p.drawLine(2, 2, l, 2); p.drawLine(2, 2, 2, l)
        p.drawLine(w - l, 2, w - 2, 2); p.drawLine(w - 2, 2, w - 2, l)
        p.drawLine(2, h - 2, l, h - 2); p.drawLine(2, h - l, 2, h - 2)
        p.drawLine(w - l, h - 2, w - 2, h - 2); p.drawLine(w - 2, h - l, w - 2, h - 2)
        p.end()


class _HoloCard(QFrame):
    def paintEvent(self, event) -> None:  # type: ignore[override]
        super().paintEvent(event)
        p = QPainter(self)
        p.setPen(QPen(QColor(0, 229, 255, 185), 1.5))
        w, h = self.width(), self.height()
        l = 10
        p.drawLine(0, 0, l, 0); p.drawLine(0, 0, 0, l)
        p.drawLine(w - l, 0, w, 0); p.drawLine(w - 1, 0, w - 1, l)
        p.drawLine(0, h - 1, l, h - 1); p.drawLine(0, h - l, 0, h)
        p.drawLine(w - l, h - 1, w, h - 1); p.drawLine(w - 1, h - l, w - 1, h)
        p.end()


class JarvisMainWindow(QMainWindow):
    state_changed = Signal(str)
    status_note = Signal(str)
    level_changed = Signal(float)
    message_added = Signal(str, str)
    ollama_health_signal = Signal(bool, str)
    confirm_request = Signal(str, str, object)
    timer_overlay_prompt = Signal(str, str, object)
    timers_changed = Signal()
    hotkey_triggered = Signal()
    command_bar_triggered = Signal()
    snip_triggered = Signal()
    now_playing_updated = Signal(str, str, bool)
    wake_triggered = Signal()
    busy_changed = Signal(bool)
    alert_triggered = Signal(str, str)
    follow_up_ready = Signal()
    overlay_toggle_requested = Signal(bool)
    automation_triggered = Signal(str, str)
    ptt_press_signal = Signal()
    ptt_release_signal = Signal()
    barge_in_signal = Signal()

    def __init__(self, config: JarvisConfig) -> None:
        super().__init__()
        self.config = config
        self._quitting = False
        self._busy = False
        self._awaiting_follow_up = False
        self._pending_follow_up = False
        self._live_mode = False
        self._task_cancel_event = threading.Event()
        self._drag_pos: QPoint | None = None
        self._state = AssistantState.IDLE

        self.setWindowTitle("N.O.V.A. — Tactical Assistant")
        self.setWindowIcon(build_tray_icon())
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Window)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.resize(1220, 740)
        self.setMinimumSize(1020, 640)

        # Mini floating orb overlay + lightweight corner HUD overlay pills
        self.mini_orb = MiniOrbOverlay()
        self.mini_orb.restore_requested.connect(self._restore_from_mini)
        self.mini_orb.talk_requested.connect(self.trigger_voice_command)
        self.hud_overlay = StarkHudOverlay()
        self.hud_overlay.stop_requested.connect(self._stop_current_task)
        self.command_bar = QuickCommandBar()
        self.command_bar.command_submitted.connect(lambda txt: self.submit_text_command(txt, speak_reply=True))
        self.region_snipper = RegionSnipper()
        self.region_snipper.region_captured.connect(self._on_region_snipped)

        # Core components
        self.tts = TextToSpeech(
            config=self.config,
            on_start=self._on_tts_start,
            on_done=self._on_tts_done,
        )
        self.stt = SpeechToText(config=self.config)
        self.productivity = ProductivityManager(
            on_alert=lambda kind, msg: self.alert_triggered.emit(kind, msg),
            on_timers_changed=lambda: self.timers_changed.emit(),
            defer_start=True,
        )
        self.timer_overlay = TimerOverlay(self.productivity)
        self.timer_overlay.hide_timer_requested.connect(
            lambda tid: self.productivity.set_timer_overlay(tid, False)
        )
        self.timer_overlay.cancel_timer_requested.connect(
            lambda tid: self.productivity.cancel_timer(tid)
        )
        self.clipboard_history = ClipboardHistoryManager()
        self.app_triggers = AppTriggerManager(
            on_trigger=lambda label, cmd: self.automation_triggered.emit(label, cmd)
        )
        self.app_triggers.enabled = bool(self.config.app_triggers_enabled)
        self.notification_watcher = NotificationWatcher(
            on_notification=lambda msg: self.alert_triggered.emit("notification", msg)
        )
        self.notification_watcher.enabled = bool(self.config.notification_reader_enabled)
        self.speaker_lock = SpeakerLock(threshold=self.config.speaker_lock_threshold)
        self.plugin_manager = PluginManager()
        self.audio_ducker = AudioDucker()
        self.audio_ducker.enabled = bool(self.config.auto_duck_audio)
        self.screen_time = ScreenTimeTracker()
        self.screen_time.enabled = bool(self.config.screen_time_enabled)
        self.window_memory = WindowMemoryTracker()
        self.window_memory.enabled = bool(self.config.window_memory_enabled)
        self.window_memory.ocr_enabled = bool(self.config.window_memory_ocr_enabled)
        self.phone_remote = PhoneRemoteServer(
            on_command=lambda txt: self.automation_triggered.emit("Phone Remote", txt),
            get_status=self._remote_status_snapshot,
            port=self.config.phone_remote_port,
        )
        self.routines = RoutineManager()
        self.routine_teacher = RoutineTeacher(self.routines)
        self.ambience = AmbiencePlayer()
        self.shield_mode = ShieldModeManager(
            on_overlay=lambda on: self.overlay_toggle_requested.emit(on),
            notification_watcher=self.notification_watcher,
            ambience=self.ambience,
        )
        self.memories = MemoryManager()
        self.automations = AutomationManager(
            on_trigger=lambda name, cmd: self.automation_triggered.emit(name, cmd)
        )
        self.shortcuts = ShortcutManager()
        self.screen_watcher = ScreenWatcher(
            config=self.config,
            on_alert=lambda msg: self.alert_triggered.emit("screen watch", msg),
        )
        self.second_brain = SecondBrain()
        self.meeting_recorder = MeetingRecorder(stt=self.stt, second_brain=self.second_brain)
        self.proactive = ProactiveMonitor(
            config=self.config,
            on_alert=lambda msg: self.alert_triggered.emit("system alert", msg),
        )
        self.barge_in = BargeInMonitor(
            on_barge_in=lambda: self.barge_in_signal.emit()
        )
        self.agent = JarvisAgent(
            config=self.config,
            confirm_callback=self._confirm_from_worker,
            on_tool_event=self._on_tool_event,
            on_status=lambda s: self.state_changed.emit(s),
            on_progress=lambda msg: self.status_note.emit(msg),
            on_overlay_toggle=lambda on: self.overlay_toggle_requested.emit(on),
            on_ask_timer_overlay=self._ask_timer_overlay_from_worker,
            clipboard_history=self.clipboard_history,
            app_triggers=self.app_triggers,
            notification_watcher=self.notification_watcher,
            speaker_lock=self.speaker_lock,
            plugin_manager=self.plugin_manager,
            on_voice_lock_changed=lambda en: self.wake_listener.set_speaker_lock(en),
            phone_remote=self.phone_remote,
            meeting_recorder=self.meeting_recorder,
            screen_time=self.screen_time,
            window_memory=self.window_memory,
            routine_teacher=self.routine_teacher,
            ambience=self.ambience,
            shield_mode=self.shield_mode,
            productivity=self.productivity,
            routines=self.routines,
            memories=self.memories,
            automations=self.automations,
            shortcuts=self.shortcuts,
            screen_watcher=self.screen_watcher,
            second_brain=self.second_brain,
            cancel_event=self._task_cancel_event,
        )
        self.ptt_listener = PushToTalkListener(
            key=self.config.ptt_key,
            on_press=lambda: self.ptt_press_signal.emit(),
            on_release=lambda: self.ptt_release_signal.emit(),
        )
        self.wake_listener = WakeWordListener(
            phrase=self.config.wake_word_phrase,
            threshold=self.config.wake_word_threshold,
            on_wake=lambda: self.wake_triggered.emit(),
            on_status=lambda msg: self.status_note.emit(msg),
            on_level=lambda lv: self.level_changed.emit(lv),
            speaker_lock=self.speaker_lock,
            speaker_lock_enabled=self.config.speaker_lock_enabled,
        )
        self.hotkey_listener = GlobalHotkeyListener(
            hotkey=self.config.global_hotkey,
            callback=lambda: self.hotkey_triggered.emit(),
        )
        self.command_bar_listener = GlobalHotkeyListener(
            hotkey=self.config.command_bar_hotkey,
            callback=lambda: self.command_bar_triggered.emit(),
        )
        self.snip_listener = GlobalHotkeyListener(
            hotkey=self.config.snip_hotkey,
            callback=lambda: self.snip_triggered.emit(),
        )

        # Connect signals
        self.state_changed.connect(self._apply_state_name)
        self.status_note.connect(self._set_status_note)
        self.level_changed.connect(self._on_level)
        self.message_added.connect(self._append_bubble)
        self.ollama_health_signal.connect(self._update_ollama_badge)
        self.confirm_request.connect(self._show_confirm_dialog)
        self.timer_overlay_prompt.connect(self._show_timer_overlay_dialog)
        self.timers_changed.connect(self.timer_overlay.refresh)
        self.hotkey_triggered.connect(self._on_hotkey)
        self.command_bar_triggered.connect(self.command_bar.toggle)
        self.snip_triggered.connect(self.region_snipper.start_snip)
        self.now_playing_updated.connect(self.hud_overlay.set_now_playing)
        self.wake_triggered.connect(self._on_wake)
        self.busy_changed.connect(self._set_busy)
        self.alert_triggered.connect(self._on_alert)
        self.follow_up_ready.connect(self._start_follow_up_listen)
        self.overlay_toggle_requested.connect(self._set_overlay_visible)
        self.automation_triggered.connect(self._on_automation)
        self.ptt_press_signal.connect(self._on_ptt_press)
        self.ptt_release_signal.connect(self._on_ptt_release)
        self.barge_in_signal.connect(self._on_barge_in)

        self._build_ui()
        self._build_tray()
        self.productivity.start()
        self.timer_overlay.refresh()

        wake_label = self.config.wake_word_phrase.title()
        self._append_bubble(
            "assistant",
            f"All systems online, {self.config.user_title}. Say '{wake_label}' or press {self.config.global_hotkey.upper()} whenever you need me.",
        )

        # Live timers
        self._clock_timer = QTimer(self)
        self._clock_timer.setInterval(1000)
        self._clock_timer.timeout.connect(self._update_clock)
        self._clock_timer.start()
        self._update_clock()

        self._telemetry_timer = QTimer(self)
        self._telemetry_timer.setInterval(2500)
        self._telemetry_timer.timeout.connect(self._refresh_telemetry)
        self._telemetry_timer.start()
        self._refresh_telemetry()

        self._health_timer = QTimer(self)
        self._health_timer.setInterval(12000)
        self._health_timer.timeout.connect(self._check_ollama_async)
        self._health_timer.start()
        self._check_ollama_async()

        # Preload Whisper STT, Piper neural voice & Second Brain notes sync asynchronously
        def _warmup() -> None:
            try:
                self.second_brain.sync_notes_and_memories(self.productivity._notes, self.memories._items)
            except Exception:
                pass
            try:
                self.stt.preload()
            except Exception:
                pass
            try:
                self.tts._ensure_piper()
            except Exception:
                pass

        threading.Thread(target=_warmup, daemon=True).start()
        self.proactive.start()
        if self.config.clipboard_history_enabled:
            self.clipboard_history.start()
        if self.config.app_triggers_enabled:
            self.app_triggers.start()
        if self.config.notification_reader_enabled:
            self.notification_watcher.start()
        if self.config.screen_time_enabled:
            self.screen_time.start()
        if self.config.window_memory_enabled:
            self.window_memory.start()
        if self.config.auto_check_updates:
            def _check_upd() -> None:
                info = updater.fetch_latest_release(timeout=6.0)
                if info and info.get("is_newer"):
                    self.alert_triggered.emit(
                        "update",
                        f"Update {info['tag']} is available. Say 'download update' to grab it.",
                    )

            threading.Thread(target=_check_upd, daemon=True).start()

        # Start hotkey, hold-to-talk PTT & wake word
        self._start_hotkey()
        if self.config.ptt_enabled:
            self.ptt_listener.start()
        if self.config.wake_word_enabled:
            self.wake_listener.start()
            self._apply_state_name(AssistantState.WAKE_LISTENING.value)
        else:
            self._set_status_note("Wake word disabled (use orb or hotkey)")

    def _build_ui(self) -> None:
        self.setStyleSheet(
            """
            QLabel { color: #dff8ff; }
            QPushButton#TopBtn {
                background-color: rgba(6, 20, 38, 190);
                color: #a5f3fc;
                border: 1px solid rgba(0, 229, 255, 70);
                border-radius: 5px;
                padding: 5px 10px;
                font-family: Consolas, monospace;
                font-size: 10px;
                font-weight: 700;
                letter-spacing: 0.8px;
            }
            QPushButton#TopBtn:hover {
                background-color: rgba(0, 229, 255, 38);
                border-color: #00e5ff;
                color: #ffffff;
            }
            QPushButton#WinBtn {
                background-color: transparent;
                color: #67e8f9;
                border: 1px solid transparent;
                border-radius: 5px;
                padding: 4px 9px;
                font-size: 12px;
                font-weight: 700;
            }
            QPushButton#WinBtn:hover {
                background-color: rgba(0, 229, 255, 35);
                color: #ffffff;
            }
            QPushButton#CloseBtn {
                background-color: transparent;
                color: #94a3b8;
                border: none;
                border-radius: 5px;
                padding: 4px 10px;
                font-size: 12px;
                font-weight: 700;
            }
            QPushButton#CloseBtn:hover {
                background-color: rgba(255, 59, 92, 200);
                color: #ffffff;
            }
            QPushButton#QuickBtn {
                background-color: rgba(5, 18, 34, 210);
                color: #bae6fd;
                border: 1px solid rgba(0, 229, 255, 60);
                border-radius: 5px;
                padding: 7px 6px;
                font-family: Consolas, monospace;
                font-size: 10px;
                font-weight: 700;
                letter-spacing: 0.5px;
            }
            QPushButton#QuickBtn:hover {
                background-color: rgba(0, 229, 255, 35);
                border-color: #00e5ff;
                color: #ffffff;
            }
            QLineEdit#CmdInput {
                background-color: rgba(4, 14, 28, 220);
                color: #ecfeff;
                border: 1px solid rgba(0, 229, 255, 100);
                border-radius: 7px;
                padding: 11px 14px;
                font-size: 13px;
            }
            QLineEdit#CmdInput:focus {
                border-color: #00e5ff;
                background-color: rgba(6, 20, 40, 235);
            }
            QPushButton#SendBtn {
                background-color: rgba(0, 184, 217, 215);
                color: #03101d;
                border: 1px solid #00e5ff;
                border-radius: 7px;
                padding: 10px 18px;
                font-family: Consolas, monospace;
                font-weight: 800;
                font-size: 12px;
                letter-spacing: 1px;
            }
            QPushButton#SendBtn:hover { background-color: #00e5ff; }
            QPushButton#SendBtn:disabled { background-color: rgba(30, 41, 59, 180); color: #64748b; border-color: #334155; }
            QPushButton#MicBtn {
                background-color: rgba(0, 229, 255, 28);
                color: #00e5ff;
                border: 1px solid rgba(0, 229, 255, 150);
                border-radius: 7px;
                padding: 10px 14px;
                font-family: Consolas, monospace;
                font-weight: 800;
                font-size: 11px;
                letter-spacing: 0.8px;
            }
            QPushButton#MicBtn:hover {
                background-color: #00e5ff;
                color: #03101d;
            }
            QScrollArea { background-color: transparent; border: none; }
            QScrollBar:vertical { background: transparent; width: 6px; margin: 2px; }
            QScrollBar::handle:vertical { background: rgba(0, 229, 255, 85); border-radius: 3px; min-height: 24px; }
            QScrollBar::handle:vertical:hover { background: rgba(0, 229, 255, 175); }
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
            """
        )

        central = _HoloCanvas()
        self.setCentralWidget(central)
        main_layout = QVBoxLayout(central)
        main_layout.setContentsMargins(18, 12, 18, 16)
        main_layout.setSpacing(12)

        # Custom draggable HUD title bar
        header = QHBoxLayout()
        header.setSpacing(8)

        brand = QLabel("N.O.V.A.")
        brand.setStyleSheet(
            "color: #00e5ff; font-family: Consolas, monospace; font-size: 20px; font-weight: 800; letter-spacing: 4px;"
        )
        header.addWidget(brand)

        sub = QLabel("// MK-VII")
        sub.setStyleSheet(
            "color: rgba(103, 232, 249, 130); font-family: Consolas, monospace; font-size: 10px; font-weight: 700; letter-spacing: 1px;"
        )
        header.addWidget(sub)

        self.ollama_badge = QLabel("● INITIALIZING")
        self.ollama_badge.setStyleSheet(
            "background-color: rgba(6, 20, 38, 210); border: 1px solid rgba(0, 229, 255, 70); border-radius: 5px; "
            "padding: 3px 9px; color: #94a3b8; font-family: Consolas, monospace; font-size: 10px; font-weight: 700;"
        )
        header.addWidget(self.ollama_badge)

        self.wake_badge = QLabel(
            f"● WAKE: {self.config.wake_word_phrase.upper()}" if self.config.wake_word_enabled else "○ WAKE: OFF"
        )
        self.wake_badge.setStyleSheet(
            "background-color: rgba(6, 20, 38, 210); border: 1px solid rgba(0, 229, 255, 95); border-radius: 5px; "
            "padding: 3px 9px; color: #38bdf8; font-family: Consolas, monospace; font-size: 10px; font-weight: 700;"
        )
        header.addWidget(self.wake_badge)

        header.addStretch()

        self.clock_lbl = QLabel("00:00:00")
        self.clock_lbl.setStyleSheet(
            "color: rgba(165, 243, 252, 200); font-family: Consolas, monospace; font-size: 11px; font-weight: 700; letter-spacing: 1.5px; padding-right: 6px;"
        )
        header.addWidget(self.clock_lbl)

        self.live_btn = QPushButton("LIVE")
        self.live_btn.setObjectName("TopBtn")
        self.live_btn.setToolTip("Toggle Live Full-Duplex Conversation Mode (with barge-in interruption)")
        self.live_btn.clicked.connect(self._toggle_live_mode)
        header.addWidget(self.live_btn)

        hub_btn = QPushButton("HUB")
        hub_btn.setObjectName("TopBtn")
        hub_btn.setToolTip("Open Command Center (Routines, Automations, Notes, Memory, Shortcuts)")
        hub_btn.clicked.connect(self._open_dashboard)
        header.addWidget(hub_btn)

        self.overlay_btn = QPushButton("OVERLAY")
        self.overlay_btn.setObjectName("TopBtn")
        self.overlay_btn.clicked.connect(lambda: self._set_overlay_visible(not self.hud_overlay.isVisible()))
        header.addWidget(self.overlay_btn)

        mini_btn = QPushButton("MINI ORB")
        mini_btn.setObjectName("TopBtn")
        mini_btn.clicked.connect(self._enter_mini_orb)
        header.addWidget(mini_btn)

        self.stop_speech_btn = QPushButton("MUTE VOICE")
        self.stop_speech_btn.setObjectName("TopBtn")
        self.stop_speech_btn.clicked.connect(self.tts.stop)
        header.addWidget(self.stop_speech_btn)

        clear_btn = QPushButton("CLEAR")
        clear_btn.setObjectName("TopBtn")
        clear_btn.clicked.connect(self._clear_chat)
        header.addWidget(clear_btn)

        settings_btn = QPushButton("SETTINGS")
        settings_btn.setObjectName("TopBtn")
        settings_btn.clicked.connect(self._open_settings)
        header.addWidget(settings_btn)

        min_btn = QPushButton("—")
        min_btn.setObjectName("WinBtn")
        min_btn.clicked.connect(self.showMinimized)
        header.addWidget(min_btn)

        hide_btn = QPushButton("✕")
        hide_btn.setObjectName("CloseBtn")
        hide_btn.setToolTip("Hide to system tray")
        hide_btn.clicked.connect(self.close)
        header.addWidget(hide_btn)

        main_layout.addLayout(header)

        # Thin cyan divider rule
        line = QFrame()
        line.setFixedHeight(1)
        line.setStyleSheet("background-color: rgba(0, 229, 255, 55);")
        main_layout.addWidget(line)

        # 3-COLUMN SCI-FI COMMAND DECK: Left Diagnostics | Center Core Stage | Right Neural Log
        body = QHBoxLayout()
        body.setSpacing(14)

        # ---------- LEFT WING: Diagnostics + Quick Protocols + Core Link ----------
        left_col = QVBoxLayout()
        left_col.setSpacing(12)

        self.telemetry = TelemetryPanel()
        self.telemetry.setFixedWidth(248)
        left_col.addWidget(self.telemetry)

        quick_card = _HoloCard()
        quick_card.setFixedWidth(248)
        quick_card.setStyleSheet(
            "QFrame { background-color: rgba(5, 14, 28, 215); border: 1px solid rgba(0, 240, 255, 65); border-radius: 6px; }"
        )
        quick_wrap = QVBoxLayout(quick_card)
        quick_wrap.setContentsMargins(10, 9, 10, 10)
        quick_wrap.setSpacing(6)
        qtitle = QLabel("▸ QUICK PROTOCOLS")
        qtitle.setStyleSheet(
            "border: none; color: #00f0ff; font-family: Consolas, monospace; font-size: 9px; font-weight: 700; letter-spacing: 1.8px;"
        )
        quick_wrap.addWidget(qtitle)

        grid = QGridLayout()
        grid.setSpacing(6)
        quick_items = [
            ("SCREENSHOT", "take a screenshot"),
            ("DESKTOP", "show desktop"),
            ("VOL -10", "volume down"),
            ("VOL +10", "volume up"),
            ("MUTE", "mute"),
            ("LOCK PC", "lock pc"),
        ]
        for idx, (label, cmd) in enumerate(quick_items):
            btn = QPushButton(label)
            btn.setObjectName("QuickBtn")
            if label == "MUTE":
                btn.clicked.connect(self._toggle_mute_quick)
            else:
                btn.clicked.connect(lambda _=False, c=cmd: self.submit_text_command(c))
            grid.addWidget(btn, idx // 2, idx % 2)
        quick_wrap.addLayout(grid)
        left_col.addWidget(quick_card)

        link_card = _HoloCard()
        link_card.setFixedWidth(248)
        link_card.setStyleSheet(
            "QFrame { background-color: rgba(5, 14, 28, 215); border: 1px solid rgba(0, 240, 255, 65); border-radius: 6px; }"
        )
        link_lay = QVBoxLayout(link_card)
        link_lay.setContentsMargins(12, 9, 12, 10)
        link_lay.setSpacing(4)
        l_hdr = QLabel("▸ NEURAL LINK")
        l_hdr.setStyleSheet(
            "border: none; color: #00f0ff; font-family: Consolas, monospace; font-size: 9px; font-weight: 700; letter-spacing: 1.8px;"
        )
        link_lay.addWidget(l_hdr)
        for txt in (
            f"VOICE  ▸ PIPER NEURAL",
            f"STT    ▸ WHISPER {self.config.stt_model_size.upper()}",
            f"PTT    ▸ HOLD {self.config.ptt_key.upper()}",
            f"HOTKEY ▸ {self.config.global_hotkey.upper()}",
        ):
            lbl = QLabel(txt)
            lbl.setStyleSheet(
                "border: none; color: rgba(165, 243, 252, 195); font-family: Consolas, monospace; font-size: 10px;"
            )
            link_lay.addWidget(lbl)
        left_col.addWidget(link_card)
        left_col.addStretch()
        body.addLayout(left_col)

        # ---------- CENTER STAGE: Giant TRON / Arc-Reactor Core + Command Dock ----------
        center_col = QVBoxLayout()
        center_col.setSpacing(12)

        stage_card = _HoloCard()
        stage_card.setStyleSheet(
            "QFrame { background-color: rgba(3, 10, 22, 155); border: 1px solid rgba(0, 240, 255, 78); border-radius: 8px; }"
        )
        stage_lay = QVBoxLayout(stage_card)
        stage_lay.setContentsMargins(18, 12, 18, 16)
        stage_lay.setSpacing(6)

        stage_hdr = QLabel("▸ HOLOGRAPHIC CORE  //  MARK VII")
        stage_hdr.setAlignment(Qt.AlignmentFlag.AlignCenter)
        stage_hdr.setStyleSheet(
            "border: none; color: rgba(0, 240, 255, 200); font-family: Consolas, monospace; font-size: 10px; font-weight: 700; letter-spacing: 2.5px;"
        )
        stage_lay.addWidget(stage_hdr)

        stage_lay.addStretch(1)
        self.orb = ArcOrbWidget()
        self.orb.clicked.connect(self.trigger_voice_command)
        stage_lay.addWidget(self.orb, alignment=Qt.AlignmentFlag.AlignCenter)
        stage_lay.addStretch(1)

        self.state_label = QLabel("ONLINE · READY")
        self.state_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.state_label.setStyleSheet(
            "border: none; color: #00f0ff; font-family: Consolas, monospace; font-size: 15px; font-weight: 800; letter-spacing: 4px;"
        )
        stage_lay.addWidget(self.state_label)

        self.note_label = QLabel(
            f"Say '{self.config.wake_word_phrase.title()}'  ·  Hold {self.config.ptt_key.upper()}  ·  Click Core"
        )
        self.note_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.note_label.setWordWrap(True)
        self.note_label.setStyleSheet(
            "border: none; color: rgba(148, 224, 245, 200); font-family: Consolas, monospace; font-size: 10px; letter-spacing: 0.8px;"
        )
        stage_lay.addWidget(self.note_label)

        center_col.addWidget(stage_card, 1)

        # Command Dock right under center core
        input_row = QHBoxLayout()
        input_row.setSpacing(8)

        self.cmd_input = QLineEdit()
        self.cmd_input.setObjectName("CmdInput")
        self.cmd_input.setPlaceholderText(f"Issue a directive, {self.config.user_title}...")
        self.cmd_input.returnPressed.connect(self._on_send_clicked)
        input_row.addWidget(self.cmd_input, 1)

        self.stop_task_btn = QPushButton("■ STOP")
        self.stop_task_btn.setToolTip("Abort current task, voice, or screen watch")
        self.stop_task_btn.setStyleSheet(
            """
            QPushButton {
                background-color: rgba(56, 12, 24, 215);
                color: #ff6b81;
                border: 1.4px solid rgba(255, 59, 92, 180);
                border-radius: 7px;
                padding: 10px 14px;
                font-family: Consolas, monospace;
                font-weight: 800;
                font-size: 11px;
                letter-spacing: 0.8px;
            }
            QPushButton:hover { background-color: #ff3b5c; color: #ffffff; }
            """
        )
        self.stop_task_btn.clicked.connect(self._stop_current_task)
        input_row.addWidget(self.stop_task_btn)

        self.mic_btn = QPushButton("◉ SPEAK")
        self.mic_btn.setObjectName("MicBtn")
        self.mic_btn.clicked.connect(self.trigger_voice_command)
        input_row.addWidget(self.mic_btn)

        self.send_btn = QPushButton("EXECUTE")
        self.send_btn.setObjectName("SendBtn")
        self.send_btn.clicked.connect(self._on_send_clicked)
        input_row.addWidget(self.send_btn)

        center_col.addLayout(input_row)
        body.addLayout(center_col, 1)

        # ---------- RIGHT WING: Neural Transcript & Tool Telemetry Log ----------
        chat_frame = _HoloCard()
        chat_frame.setFixedWidth(360)
        chat_frame.setStyleSheet(
            "QFrame { background-color: rgba(4, 12, 24, 210); border: 1px solid rgba(0, 240, 255, 65); border-radius: 6px; }"
        )
        chat_frame_layout = QVBoxLayout(chat_frame)
        chat_frame_layout.setContentsMargins(10, 9, 10, 10)
        chat_frame_layout.setSpacing(6)

        log_hdr = QLabel("▸ NEURAL TRANSCRIPT")
        log_hdr.setStyleSheet(
            "border: none; color: #00f0ff; font-family: Consolas, monospace; font-size: 9px; font-weight: 700; letter-spacing: 1.8px;"
        )
        chat_frame_layout.addWidget(log_hdr)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.chat_container = QWidget()
        self.chat_container.setStyleSheet("background-color: transparent;")
        self.chat_layout = QVBoxLayout(self.chat_container)
        self.chat_layout.setContentsMargins(4, 4, 4, 4)
        self.chat_layout.setSpacing(9)
        self.chat_layout.addStretch()
        self.scroll.setWidget(self.chat_container)
        chat_frame_layout.addWidget(self.scroll)

        body.addWidget(chat_frame)
        main_layout.addLayout(body, 1)

    # ---------- Frameless Window Drag ----------

    def mousePressEvent(self, event) -> None:  # type: ignore[override]
        if event.button() == Qt.MouseButton.LeftButton and event.position().y() < 56:
            self._drag_pos = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:  # type: ignore[override]
        if self._drag_pos is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag_pos)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # type: ignore[override]
        self._drag_pos = None
        super().mouseReleaseEvent(event)

    # ---------- Mini Orb Mode ----------

    def _enter_mini_orb(self) -> None:
        self.hide()
        screen = QApplication.primaryScreen().availableGeometry()
        self.mini_orb.move(screen.right() - self.mini_orb.width() - 24, screen.bottom() - self.mini_orb.height() - 28)
        self.mini_orb.set_state(self._state)
        self.mini_orb.show()

    def _restore_from_mini(self) -> None:
        self.mini_orb.hide()
        self._restore_window()

    def _build_tray(self) -> None:
        self.tray = QSystemTrayIcon(build_tray_icon(), self)
        self.tray.setToolTip("N.O.V.A. — Tactical Assistant")

        menu = QMenu()
        menu.setStyleSheet(
            """
            QMenu { background-color: #061224; color: #dff8ff; border: 1px solid rgba(0,229,255,110); padding: 4px; }
            QMenu::item { padding: 6px 18px; border-radius: 4px; font-family: Consolas, monospace; font-size: 11px; }
            QMenu::item:selected { background-color: #00b8d9; color: #03101d; }
            """
        )

        act_show = QAction("Open N.O.V.A. HUD", self)
        act_show.triggered.connect(self._restore_from_mini)
        menu.addAction(act_show)

        self.act_overlay_toggle = QAction("Stark HUD Overlay", self)
        self.act_overlay_toggle.setCheckable(True)
        self.act_overlay_toggle.triggered.connect(self._set_overlay_visible)
        menu.addAction(self.act_overlay_toggle)

        act_mini = QAction("Mini Floating Orb", self)
        act_mini.triggered.connect(self._enter_mini_orb)
        menu.addAction(act_mini)

        act_talk = QAction("Speak to N.O.V.A.", self)
        act_talk.triggered.connect(self.trigger_voice_command)
        menu.addAction(act_talk)

        act_bar = QAction("Quick Command Bar (Alt+Space)", self)
        act_bar.triggered.connect(self.command_bar.toggle)
        menu.addAction(act_bar)

        act_snip = QAction("Snip & Ask Region (Ctrl+Shift+S)", self)
        act_snip.triggered.connect(self.region_snipper.start_snip)
        menu.addAction(act_snip)

        menu.addSeparator()
        shield_menu = menu.addMenu("Shield Mode")
        shield_menu.addAction("Engage Gaming Shield", lambda: self.submit_text_command("gaming shield", speak_reply=True))
        shield_menu.addAction("Engage Focus Shield", lambda: self.submit_text_command("focus shield", speak_reply=True))
        shield_menu.addAction("Shield Off", lambda: self.submit_text_command("shield off", speak_reply=True))

        amb_menu = menu.addMenu("Ambient Soundscape")
        amb_menu.addAction("Arc Reactor Hum", lambda: self.submit_text_command("play arc hum", speak_reply=True))
        amb_menu.addAction("Soft Rain", lambda: self.submit_text_command("play rain", speak_reply=True))
        amb_menu.addAction("Brown Noise", lambda: self.submit_text_command("play brown noise", speak_reply=True))
        amb_menu.addAction("Deep Space Drone", lambda: self.submit_text_command("play deep space", speak_reply=True))
        amb_menu.addSeparator()
        amb_menu.addAction("Stop Ambience", lambda: self.submit_text_command("stop ambience", speak_reply=True))

        menu.addAction("Start Focus Pomodoro (25/5)", lambda: self.submit_text_command("start focus mode", speak_reply=True))
        menu.addAction("Run Diagnostics", lambda: self.submit_text_command("run diagnostics", speak_reply=True))
        menu.addSeparator()

        self.act_wake_toggle = QAction(f"Wake Word ('{self.config.wake_word_phrase.title()}')", self)
        self.act_wake_toggle.setCheckable(True)
        self.act_wake_toggle.setChecked(self.config.wake_word_enabled)
        self.act_wake_toggle.triggered.connect(self._toggle_wake_word)
        menu.addAction(self.act_wake_toggle)

        act_settings = QAction("Settings...", self)
        act_settings.triggered.connect(self._open_settings)
        menu.addAction(act_settings)

        menu.addSeparator()
        act_quit = QAction("Quit N.O.V.A.", self)
        act_quit.triggered.connect(self.quit_app)
        menu.addAction(act_quit)

        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self._on_tray_activated)
        self.tray.show()

    # ---------- Window & Tray Lifecycle ----------

    def _restore_window(self) -> None:
        self.mini_orb.hide()
        self.showNormal()
        self.raise_()
        self.activateWindow()
        self.cmd_input.setFocus()

    def _on_tray_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.DoubleClick,
        ):
            if self.isVisible() and not self.isMinimized():
                self.hide()
            else:
                self._restore_window()

    def closeEvent(self, event) -> None:  # type: ignore[override]
        if not self._quitting and self.config.minimize_to_tray_on_close:
            event.ignore()
            self.hide()
            if self.config.show_notifications:
                self.tray.showMessage(
                    "N.O.V.A.",
                    "Running quietly in the background.",
                    QSystemTrayIcon.MessageIcon.Information,
                    2000,
                )
            return
        self._cleanup()
        event.accept()

    def quit_app(self) -> None:
        self._quitting = True
        self._cleanup()
        QApplication.quit()

    def _cleanup(self) -> None:
        self._clock_timer.stop()
        self._telemetry_timer.stop()
        self._health_timer.stop()
        self.mini_orb.hide()
        self.hud_overlay.hide_overlay()
        self.command_bar.hide()
        self.region_snipper.hide()
        self.timer_overlay.shutdown()
        self.hotkey_listener.stop()
        self.command_bar_listener.stop()
        self.snip_listener.stop()
        self.ambience.stop()
        self.ptt_listener.stop()
        self.wake_listener.stop()
        self.productivity.stop()
        self.automations.stop()
        self.clipboard_history.stop()
        self.app_triggers.stop()
        self.notification_watcher.stop()
        self.screen_time.stop()
        self.window_memory.stop()
        self.phone_remote.stop()
        self.audio_ducker.restore()
        self.proactive.stop()
        self.barge_in.stop()
        self.screen_watcher.stop_watching()
        self.stt.cancel_recording()
        self.tts.shutdown()
        self.tray.hide()

    # ---------- UI Updates ----------

    def _update_clock(self) -> None:
        self.clock_lbl.setText(datetime.now().strftime("%H:%M:%S"))

    def _apply_state_name(self, name: str) -> None:
        try:
            st = AssistantState(name)
        except ValueError:
            st = AssistantState.IDLE
        self._state = st
        self.orb.set_state(st)
        self.mini_orb.set_state(st)
        self.hud_overlay.set_state(st)
        labels = {
            AssistantState.IDLE: ("STANDBY", "#00e5ff"),
            AssistantState.WAKE_LISTENING: ("ONLINE · READY", "#00e5ff"),
            AssistantState.LISTENING: ("LISTENING", "#00ffa3"),
            AssistantState.TRANSCRIBING: ("DECODING", "#38bdf8"),
            AssistantState.THINKING: ("ANALYZING", "#ffb703"),
            AssistantState.ACTING: ("EXECUTING", "#a78bfa"),
            AssistantState.SPEAKING: ("TRANSMITTING", "#7dd3fc"),
            AssistantState.ERROR: ("SYSTEM FAULT", "#ff3b5c"),
        }
        text, color = labels.get(st, ("STANDBY", "#00e5ff"))
        self.state_label.setText(text)
        self.state_label.setStyleSheet(
            f"border: none; color: {color}; font-family: Consolas, monospace; font-size: 12px; font-weight: 800; letter-spacing: 2.5px;"
        )

    def _set_status_note(self, text: str) -> None:
        self.note_label.setText(text)

    def _on_level(self, level: float) -> None:
        self.orb.set_level(level)
        self.mini_orb.set_level(level)
        self.hud_overlay.set_level(level)

    def _set_busy(self, busy: bool) -> None:
        self._busy = busy
        self.send_btn.setEnabled(not busy)
        self.hud_overlay.set_task_active(busy)
        self.mic_btn.setText("⏹ STOP" if busy and self._state == AssistantState.LISTENING else "◉ SPEAK")

    def _stop_current_task(self) -> None:
        """Immediately abort active recording, speech, autonomous UI task, or screen watch."""
        self._task_cancel_event.set()
        self._pending_follow_up = False
        self.stt.cancel_recording()
        self.tts.stop()
        self.barge_in.stop()
        self.screen_watcher.stop_watching()
        self.hud_overlay.set_task_active(False)
        self.status_note.emit("Task stopped, sir.")
        self._resume_idle_state()

    def _append_bubble(self, role: str, text: str) -> None:
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)

        bubble = QLabel()
        bubble.setWordWrap(True)
        bubble.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        bubble.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Preferred)
        bubble.setMaximumWidth(560)

        ts = datetime.now().strftime("%H:%M")
        safe = html.escape(text).replace("\n", "<br>")

        if role == "user":
            bubble.setText(
                f"<span style='color:#ecfeff;font-size:13px;'>{safe}</span><br>"
                f"<span style='color:#67e8f9;font-family:Consolas,monospace;font-size:9px;letter-spacing:1px;'>USER · {ts}</span>"
            )
            bubble.setStyleSheet(
                "background-color: rgba(0, 120, 168, 95); border: 1px solid rgba(0, 229, 255, 130); "
                "border-radius: 6px; padding: 9px 13px;"
            )
            row.addStretch()
            row.addWidget(bubble)
        elif role == "tool":
            bubble.setMaximumWidth(620)
            bubble.setText(
                f"<span style='color:#c4b5fd;font-size:10px;font-family:Consolas,monospace;'>▸ {safe}</span>"
            )
            bubble.setStyleSheet(
                "background-color: rgba(30, 22, 62, 170); border: 1px solid rgba(139, 92, 246, 110); "
                "border-radius: 4px; padding: 4px 10px;"
            )
            row.addWidget(bubble)
            row.addStretch()
        else:
            bubble.setText(
                f"<span style='color:#e0faff;font-size:13px;'>{safe}</span><br>"
                f"<span style='color:#00e5ff;font-family:Consolas,monospace;font-size:9px;letter-spacing:1px;'>{html.escape(self.config.assistant_name)} · {ts}</span>"
            )
            bubble.setStyleSheet(
                "background-color: rgba(6, 22, 42, 210); border: 1px solid rgba(0, 229, 255, 80); "
                "border-left: 3px solid #00e5ff; border-radius: 6px; padding: 9px 13px;"
            )
            row.addWidget(bubble)
            row.addStretch()

        if role in ("user", "assistant") and self.config.subtitle_overlay_enabled:
            self.hud_overlay.show_subtitle(text, seconds=6.5 if role == "assistant" else 4.0)
        insert_idx = max(0, self.chat_layout.count() - 1)
        self.chat_layout.insertLayout(insert_idx, row)
        QTimer.singleShot(30, self._scroll_to_bottom)

    def _scroll_to_bottom(self) -> None:
        bar = self.scroll.verticalScrollBar()
        bar.setValue(bar.maximum())

    def _clear_chat(self) -> None:
        self.agent.clear_history()
        while self.chat_layout.count() > 1:
            item = self.chat_layout.takeAt(0)
            if item.layout():
                while item.layout().count():
                    child = item.layout().takeAt(0)
                    if child.widget():
                        child.widget().deleteLater()
            elif item.widget():
                item.widget().deleteLater()
        self._append_bubble("assistant", f"Log cleared, {self.config.user_title}. Standing by.")

    def _refresh_telemetry(self) -> None:
        try:
            data = get_system_status_data()
            self.telemetry.update_stats(data)
            self.hud_overlay.set_stats(data)
        except Exception:
            pass
        if self.hud_overlay.isVisible() and self.config.now_playing_overlay_enabled:
            if not getattr(self, "_np_busy", False):
                self._np_busy = True

                def _poll_np() -> None:
                    try:
                        np = get_now_playing_data()
                        t = str(np.get("title") or "").strip()
                        a = str(np.get("artist") or "").strip()
                        playing = "playing" in str(np.get("status") or "").lower()
                        self.now_playing_updated.emit(t, a, playing)
                    except Exception:
                        pass
                    finally:
                        self._np_busy = False

                threading.Thread(target=_poll_np, daemon=True).start()

    def _set_overlay_visible(self, visible: bool) -> None:
        if visible:
            self.hud_overlay.show_overlay()
            self.overlay_btn.setText("OVERLAY ✓")
        else:
            self.hud_overlay.hide_overlay()
            self.overlay_btn.setText("OVERLAY")
        if hasattr(self, "act_overlay_toggle"):
            self.act_overlay_toggle.setChecked(bool(visible))

    def _check_ollama_async(self) -> None:
        def _worker() -> None:
            if (self.config.ai_provider or "gemini").lower() == "gemini":
                if resolve_gemini_key(self.config.gemini_api_key):
                    self.ollama_health_signal.emit(True, f"GEMINI · {self.config.gemini_model.upper()}")
                else:
                    self.ollama_health_signal.emit(False, "ADD GEMINI KEY")
                return
            client = OllamaClient(self.config.ollama_host)
            if not client.is_running():
                self.ollama_health_signal.emit(False, "OLLAMA OFFLINE")
                return
            try:
                models = client.list_models(timeout=2.0)
                if self.config.ollama_model in models:
                    self.ollama_health_signal.emit(True, f"OLLAMA · {self.config.ollama_model.upper()}")
                else:
                    self.ollama_health_signal.emit(False, f"MISSING {self.config.ollama_model.upper()}")
            except Exception:
                self.ollama_health_signal.emit(True, "OLLAMA ONLINE")

        threading.Thread(target=_worker, daemon=True).start()

    def _update_ollama_badge(self, ok: bool, text: str) -> None:
        if ok:
            self.ollama_badge.setText(f"● {text}")
            self.ollama_badge.setStyleSheet(
                "background-color: rgba(0, 48, 38, 210); border: 1px solid rgba(0, 255, 163, 140); border-radius: 5px; "
                "padding: 3px 9px; color: #00ffa3; font-family: Consolas, monospace; font-size: 10px; font-weight: 700;"
            )
        else:
            self.ollama_badge.setText(f"● {text}")
            self.ollama_badge.setStyleSheet(
                "background-color: rgba(56, 12, 24, 210); border: 1px solid rgba(255, 59, 92, 150); border-radius: 5px; "
                "padding: 3px 9px; color: #ff6b81; font-family: Consolas, monospace; font-size: 10px; font-weight: 700;"
            )

    def _update_wake_badge(self) -> None:
        if self.config.wake_word_enabled:
            self.wake_badge.setText(f"● WAKE: {self.config.wake_word_phrase.upper()}")
            self.wake_badge.setStyleSheet(
                "background-color: rgba(6, 20, 38, 210); border: 1px solid rgba(0, 229, 255, 110); border-radius: 5px; "
                "padding: 3px 9px; color: #00e5ff; font-family: Consolas, monospace; font-size: 10px; font-weight: 700;"
            )
        else:
            self.wake_badge.setText("○ WAKE: OFF")
            self.wake_badge.setStyleSheet(
                "background-color: rgba(6, 20, 38, 170); border: 1px solid #334155; border-radius: 5px; "
                "padding: 3px 9px; color: #64748b; font-family: Consolas, monospace; font-size: 10px; font-weight: 700;"
            )
        self.act_wake_toggle.setChecked(self.config.wake_word_enabled)

    # ---------- Commands, Voice & Hotkey ----------

    def _play_chime(self) -> None:
        play_wake_chime()

    def _on_send_clicked(self) -> None:
        text = self.cmd_input.text().strip()
        if not text:
            return
        self.cmd_input.clear()
        self.submit_text_command(text)

    def _toggle_mute_quick(self) -> None:
        from jarvis.tools.system_ctrl import get_volume_info, set_mute

        info = get_volume_info()
        target = not bool(info.get("muted"))
        res = set_mute(target)
        self.message_added.emit("tool", f"set_mute({target}) → {res}")

    def submit_text_command(self, text: str, speak_reply: bool = True) -> None:
        if self._busy:
            return
        self._task_cancel_event.clear()
        self.tts.stop()
        self.message_added.emit("user", text)
        self.busy_changed.emit(True)
        self.wake_listener.pause()

        def _worker() -> None:
            try:
                reply = self.agent.handle_message(text)
                self.message_added.emit("assistant", reply)
                if not self.isVisible() and not self.mini_orb.isVisible() and self.config.show_notifications:
                    self.tray.showMessage("N.O.V.A.", reply, QSystemTrayIcon.MessageIcon.Information, 3000)
                if speak_reply and self.config.tts_enabled and self.config.auto_speak_responses:
                    self.tts.speak(reply)
                else:
                    self._resume_idle_state()
            except Exception as exc:
                self.state_changed.emit(AssistantState.ERROR.value)
                self.message_added.emit("assistant", f"Error: {exc}")
                self._resume_idle_state()
            finally:
                self.busy_changed.emit(False)

        threading.Thread(target=_worker, daemon=True).start()

    def trigger_voice_command(self, follow_up: bool = False) -> None:
        if self._busy:
            if self._state == AssistantState.LISTENING:
                self.stt.cancel_recording()
            return
        self._task_cancel_event.clear()
        self.tts.stop()
        self.wake_listener.pause()
        self._pending_follow_up = False
        self._awaiting_follow_up = follow_up
        self.busy_changed.emit(True)
        self.state_changed.emit(AssistantState.LISTENING.value)
        if follow_up:
            self.status_note.emit("Listening for follow-up...")
        else:
            self.status_note.emit("Awaiting your directive...")
            self._play_chime()

        def _worker() -> None:
            try:
                import time

                time.sleep(0.22 if not follow_up else 0.18)
                timeout_s = float(self.config.follow_up_seconds) if follow_up else 5.0
                heard = self.stt.listen_and_transcribe(
                    on_level=lambda lv: self.level_changed.emit(lv),
                    on_status=lambda s: self.state_changed.emit(s) if s in ("transcribing",) else self.status_note.emit(s),
                    initial_timeout=timeout_s,
                )
                cleaned = heard.lower().strip(".,!? ")
                wake = self.config.wake_word_phrase.strip().lower()
                if not cleaned or cleaned in {wake, f"hey {wake}"}:
                    if not follow_up:
                        self.status_note.emit("No command detected.")
                    self._resume_idle_state()
                    return

                if cleaned in {"stop live mode", "end live mode", "exit live mode", "goodbye"}:
                    self._live_mode = False
                    self.live_btn.setText("LIVE")
                    self.tts.speak("Standing by, sir.")
                    self._resume_idle_state()
                    return
                self.message_added.emit("user", heard)
                reply = self.agent.handle_message(heard)
                self.message_added.emit("assistant", reply)
                if not self.isVisible() and not self.mini_orb.isVisible() and self.config.show_notifications:
                    self.tray.showMessage("N.O.V.A.", reply, QSystemTrayIcon.MessageIcon.Information, 3000)
                if (self._live_mode or self.config.follow_up_enabled) and not cleaned.startswith(("lock ", "sleep", "shutdown", "restart")):
                    self._pending_follow_up = True
                if self.config.tts_enabled and self.config.auto_speak_responses:
                    self.tts.speak(reply)
                else:
                    self._pending_follow_up = False
                    self._resume_idle_state()
            except Exception as exc:
                self._pending_follow_up = False
                self.state_changed.emit(AssistantState.ERROR.value)
                self.status_note.emit(f"Voice error: {exc}")
                self.message_added.emit("assistant", f"Voice error: {exc}")
                QTimer.singleShot(2500, self._resume_idle_state)
            finally:
                self._awaiting_follow_up = False
                self.busy_changed.emit(False)

        threading.Thread(target=_worker, daemon=True).start()

    def _start_follow_up_listen(self) -> None:
        if not self._busy and not self.tts.is_speaking:
            self.trigger_voice_command(follow_up=True)

    def _on_wake(self) -> None:
        if self._busy or self.tts.is_speaking:
            self.wake_listener.resume()
            return
        self.status_note.emit("Wake word recognized.")
        self.trigger_voice_command()

    def _on_hotkey(self) -> None:
        if not self.mini_orb.isVisible():
            self._restore_window()
        self.trigger_voice_command()

    def _toggle_live_mode(self) -> None:
        self._live_mode = not self._live_mode
        if self._live_mode:
            self.live_btn.setText("LIVE ●")
            self.live_btn.setStyleSheet(
                "background-color: rgba(0, 255, 163, 45); color: #00ffa3; border: 1px solid #00ffa3; "
                "border-radius: 5px; padding: 5px 10px; font-family: Consolas, monospace; font-size: 10px; font-weight: 800;"
            )
            self.trigger_voice_command()
        else:
            self.live_btn.setText("LIVE")
            self.live_btn.setStyleSheet("")
            self.barge_in.stop()
            self.tts.stop()
            self._resume_idle_state()

    def _on_barge_in(self) -> None:
        if self._live_mode and self.tts.is_speaking:
            self.barge_in.stop()
            self._pending_follow_up = False
            self.tts.stop()
            self.trigger_voice_command(follow_up=True)

    def _on_tts_start(self) -> None:
        self.wake_listener.pause()
        self.audio_ducker.duck()
        self.state_changed.emit(AssistantState.SPEAKING.value)
        self.status_note.emit("Transmitting response..." if not self._live_mode else "Speaking (interrupt anytime)...")
        if self._live_mode:
            self.barge_in.start()

    def _on_tts_done(self) -> None:
        self.barge_in.stop()
        self.audio_ducker.restore()
        if self._pending_follow_up and not self._busy and (self._live_mode or self.config.follow_up_enabled):
            self._pending_follow_up = False
            self.follow_up_ready.emit()
            return
        self._resume_idle_state()

    def _remote_status_snapshot(self) -> Dict[str, object]:
        try:
            st = get_system_status_data()
            return {
                "cpu": int(st.get("cpu_percent") or 0),
                "ram": int(st.get("ram_percent") or 0),
                "timers": len(self.productivity.active_timers()),
            }
        except Exception:
            return {"cpu": 0, "ram": 0, "timers": 0}

    def _resume_idle_state(self) -> None:
        wake_label = self.config.wake_word_phrase.title()
        if self.config.wake_word_enabled:
            self.wake_listener.resume()
            self.state_changed.emit(AssistantState.WAKE_LISTENING.value)
            self.status_note.emit(f"Say '{wake_label}' or click the core")
        else:
            self.state_changed.emit(AssistantState.IDLE.value)
            self.status_note.emit(f"Press {self.config.global_hotkey.upper()} or click the core")

    def _on_automation(self, name: str, cmd: str) -> None:
        play_alert_chime()
        self.submit_text_command(cmd, speak_reply=True)

    def _on_alert(self, kind: str, msg: str) -> None:
        play_alert_chime()
        self._append_bubble("assistant", f"⏰ {msg}")
        self.tray.showMessage(
            f"N.O.V.A. — {kind.title()}",
            msg,
            QSystemTrayIcon.MessageIcon.Information,
            6000,
        )
        if self.config.tts_enabled:
            self.tts.speak(msg)

    def _on_tool_event(self, name: str, args: Dict[str, object], result: str) -> None:
        arg_txt = ", ".join(f"{k}={v!r}" for k, v in args.items())
        self.message_added.emit("tool", f"{name}({arg_txt}) → {result}")

    # ---------- Safety Confirmation Bridge ----------

    def _confirm_from_worker(self, action_name: str, message: str, _args: Dict[str, object]) -> bool:
        holder = {"event": threading.Event(), "approved": False}
        self.confirm_request.emit(action_name, message, holder)
        holder["event"].wait(timeout=60.0)
        return bool(holder["approved"])

    def _show_confirm_dialog(self, action_name: str, message: str, holder: object) -> None:
        data = holder  # type: ignore[assignment]
        self.status_note.emit("Awaiting confirmation...")
        dlg = ConfirmActionDialog(
            action_name,
            message,
            self if self.isVisible() else None,
            tts=self.tts,
            vosk_model=self.wake_listener.get_model(),
            ask_by_voice=bool(self.config.confirm_by_voice and self.config.tts_enabled),
        )
        approved = dlg.exec() == ConfirmActionDialog.DialogCode.Accepted
        data["approved"] = approved
        data["event"].set()

    def _ask_timer_overlay_from_worker(self, label: str, duration: str) -> bool:
        holder = {"event": threading.Event(), "approved": False}
        self.timer_overlay_prompt.emit(label, duration, holder)
        holder["event"].wait(timeout=60.0)
        return bool(holder["approved"])

    def _show_timer_overlay_dialog(self, label: str, duration: str, holder: object) -> None:
        data = holder  # type: ignore[assignment]
        self.status_note.emit("Timer overlay prompt...")
        clean = (label or "Timer").strip()
        if clean.lower() == "timer":
            prompt = f"Show your {duration} timer as a small digital overlay, {self.config.user_title}?"
        else:
            prompt = f"Show timer {clean} as a small digital overlay, {self.config.user_title}?"
        dlg = ConfirmActionDialog(
            "timer_overlay",
            prompt,
            self if self.isVisible() else None,
            tts=self.tts,
            vosk_model=self.wake_listener.get_model(),
            ask_by_voice=bool(self.config.confirm_by_voice and self.config.tts_enabled),
            badge_text="TIMER OVERLAY",
            title_text="Show Digital Overlay?",
            yes_label="Yes, Show Overlay",
            no_label="No, Background",
            accent_color="#00f0ff",
            confirm_bg="#0891b2",
            confirm_hover="#06b6d4",
        )
        approved = dlg.exec() == ConfirmActionDialog.DialogCode.Accepted
        data["approved"] = approved
        data["event"].set()

    # ---------- Settings & Hotkey ----------

    def _start_hotkey(self) -> None:
        ok = self.hotkey_listener.start()
        if not ok and self.hotkey_listener.error:
            self.status_note.emit(self.hotkey_listener.error)
        self.command_bar_listener.start()
        self.snip_listener.start()

    def _on_region_snipped(self, jpeg_bytes: bytes) -> None:
        self.status_note.emit("Analyzing selected region...")
        self.state_changed.emit(AssistantState.THINKING.value)

        def _worker() -> None:
            try:
                ans = inspect_image_bytes(
                    jpeg_bytes,
                    "Briefly explain what is shown in this screenshot region.",
                    self.config,
                )
            except Exception as exc:
                ans = f"Couldn't analyze that region: {exc}"
            self.message_added.emit("assistant", ans)
            if self.config.tts_enabled:
                self.tts.speak(ans)
            else:
                self.state_changed.emit(AssistantState.IDLE.value)

        threading.Thread(target=_worker, daemon=True).start()

    def _toggle_wake_word(self, checked: bool) -> None:
        self.config.wake_word_enabled = bool(checked)
        self.config.save()
        self._apply_wake_setting()

    def _apply_wake_setting(self) -> None:
        self._update_wake_badge()
        self.act_wake_toggle.setText(f"Wake Word ('{self.config.wake_word_phrase.title()}')")
        self.wake_listener.set_phrase(self.config.wake_word_phrase)
        self.wake_listener.set_threshold(self.config.wake_word_threshold)
        self.speaker_lock.set_threshold(self.config.speaker_lock_threshold)
        self.wake_listener.set_speaker_lock(self.config.speaker_lock_enabled)
        self.app_triggers.enabled = bool(self.config.app_triggers_enabled)
        self.notification_watcher.enabled = bool(self.config.notification_reader_enabled)
        self.audio_ducker.enabled = bool(self.config.auto_duck_audio)
        self.screen_time.enabled = bool(self.config.screen_time_enabled)
        self.window_memory.enabled = bool(self.config.window_memory_enabled)
        self.window_memory.ocr_enabled = bool(self.config.window_memory_ocr_enabled)
        if self.config.screen_time_enabled:
            self.screen_time.start()
        if self.config.window_memory_enabled:
            self.window_memory.start()
        if self.config.clipboard_history_enabled:
            self.clipboard_history.start()
        else:
            self.clipboard_history.stop()
        if self.config.app_triggers_enabled:
            self.app_triggers.start()
        if self.config.notification_reader_enabled:
            self.notification_watcher.start()
        if self.config.wake_word_enabled:
            self.wake_listener.start()
            self.wake_listener.resume()
            if not self._busy:
                self._apply_state_name(AssistantState.WAKE_LISTENING.value)
        else:
            self.wake_listener.stop()
            if not self._busy:
                self._apply_state_name(AssistantState.IDLE.value)
                self._set_status_note("Wake word disabled")

    def _on_ptt_press(self) -> None:
        if not self.config.ptt_enabled or self._busy:
            return
        self.trigger_voice_command()

    def _on_ptt_release(self) -> None:
        if self._busy and self._state == AssistantState.LISTENING:
            self.stt.finish_recording_now()

    def _open_dashboard(self) -> None:
        dlg = DashboardDialog(
            routines=self.routines,
            automations=self.automations,
            productivity=self.productivity,
            memories=self.memories,
            shortcuts=self.shortcuts,
            on_run_command=lambda cmd: self.submit_text_command(cmd, speak_reply=True),
            parent=self,
            app_triggers=self.app_triggers,
            clipboard_history=self.clipboard_history,
            speaker_lock=self.speaker_lock,
            phone_remote=self.phone_remote,
            screen_time=self.screen_time,
            plugin_manager=self.plugin_manager,
        )
        dlg.exec()

    def _open_settings(self) -> None:
        prev_hotkey = self.config.global_hotkey
        dlg = SettingsDialog(self.config, self)
        if dlg.exec() == SettingsDialog.DialogCode.Accepted:
            self.agent.reload_config(self.config)
            self.tts.update_config(self.config)
            self.stt.update_config(self.config)
            self.screen_watcher.update_config(self.config)
            self.proactive.update_config(self.config)
            self.ptt_listener.set_key(self.config.ptt_key)
            if self.config.ptt_enabled:
                self.ptt_listener.start()
            else:
                self.ptt_listener.stop()
            if self.config.global_hotkey != prev_hotkey:
                self.hotkey_listener.hotkey = self.config.global_hotkey
                self._start_hotkey()
            self._apply_wake_setting()
            self._check_ollama_async()
