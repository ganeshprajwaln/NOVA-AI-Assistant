from __future__ import annotations

import ctypes
import math
import sys

from PySide6.QtCore import QObject, QPointF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QApplication, QPushButton, QVBoxLayout, QWidget

from jarvis.state import AssistantState

_STATE_COLOR = {
    AssistantState.IDLE: QColor("#00f0ff"),
    AssistantState.WAKE_LISTENING: QColor("#00f0ff"),
    AssistantState.LISTENING: QColor("#00ffaa"),
    AssistantState.TRANSCRIBING: QColor("#38bdf8"),
    AssistantState.THINKING: QColor("#ffb703"),
    AssistantState.ACTING: QColor("#a78bfa"),
    AssistantState.SPEAKING: QColor("#7dd3fc"),
    AssistantState.ERROR: QColor("#ff3b5c"),
}

_GWL_EXSTYLE = -20
_WS_EX_LAYERED = 0x00080000
_WS_EX_TRANSPARENT = 0x00000020
_WS_EX_TOOLWINDOW = 0x00000080
_WS_EX_APPWINDOW = 0x00040000
_WS_EX_NOACTIVATE = 0x08000000
_HWND_TOPMOST = -1
_SWP_NOSIZE = 0x0001
_SWP_NOMOVE = 0x0002
_SWP_NOACTIVATE = 0x0010
_SWP_FRAMECHANGED = 0x0020

_PAD = 16


def _apply_win32_overlay_styles(widget: QWidget, click_through: bool) -> None:
    """Apply native Win32 extended styles so overlay pills never act like a normal app window."""
    if sys.platform != "win32":
        return
    try:
        hwnd = int(widget.winId())
        user32 = ctypes.windll.user32
        is_64 = ctypes.sizeof(ctypes.c_void_p) == 8
        get_long = user32.GetWindowLongPtrW if is_64 else user32.GetWindowLongW
        set_long = user32.SetWindowLongPtrW if is_64 else user32.SetWindowLongW
        get_long.argtypes = [ctypes.c_void_p, ctypes.c_int]
        get_long.restype = ctypes.c_ssize_t
        set_long.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_ssize_t]
        set_long.restype = ctypes.c_ssize_t
        user32.SetWindowPos.argtypes = [
            ctypes.c_void_p,
            ctypes.c_void_p,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_uint,
        ]

        ex_style = int(get_long(hwnd, _GWL_EXSTYLE))
        ex_style &= ~_WS_EX_APPWINDOW
        ex_style |= _WS_EX_TOOLWINDOW | _WS_EX_NOACTIVATE
        if click_through:
            ex_style |= _WS_EX_LAYERED | _WS_EX_TRANSPARENT
        else:
            ex_style &= ~_WS_EX_TRANSPARENT
        set_long(hwnd, _GWL_EXSTYLE, ex_style)
        user32.SetWindowPos(
            hwnd,
            ctypes.c_void_p(_HWND_TOPMOST),
            0,
            0,
            0,
            0,
            _SWP_NOMOVE | _SWP_NOSIZE | _SWP_NOACTIVATE | _SWP_FRAMECHANGED,
        )
    except Exception:
        pass


class _OverlayStopPill(QWidget):
    """Compact clickable STOP button shown at top-center only while a task is running."""

    clicked = Signal()

    def __init__(self) -> None:
        super().__init__(None)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setFixedSize(124, 34)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.btn = QPushButton("■  STOP")
        self.btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn.setStyleSheet(
            """
            QPushButton {
                background-color: rgba(42, 8, 18, 228);
                color: #ff6b81;
                border: 1.5px solid #ff3b5c;
                border-radius: 17px;
                font-family: Consolas, monospace;
                font-size: 11px;
                font-weight: 800;
                letter-spacing: 1px;
                padding: 5px 12px;
            }
            QPushButton:hover { background-color: #ff3b5c; color: #ffffff; }
            """
        )
        self.btn.clicked.connect(self.clicked.emit)
        lay.addWidget(self.btn)

    def showEvent(self, event) -> None:  # type: ignore[override]
        super().showEvent(event)
        _apply_win32_overlay_styles(self, click_through=False)


class _BrandPillOverlay(QWidget):
    """Tiny click-through top-left N.O.V.A. indicator pill."""

    def __init__(self) -> None:
        super().__init__(None)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowTransparentForInput
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setFixedSize(138, 34)

        self._state = AssistantState.WAKE_LISTENING
        self._level = 0.0
        self._phase = 0.0

    def showEvent(self, event) -> None:  # type: ignore[override]
        super().showEvent(event)
        _apply_win32_overlay_styles(self, click_through=True)

    def paintEvent(self, event) -> None:  # type: ignore[override]
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)

        bw, bh = self.width(), self.height()
        accent = _STATE_COLOR.get(self._state, QColor("#00f0ff"))

        p.setBrush(QColor(3, 12, 26, 200))
        border_c = QColor(accent)
        border_c.setAlpha(165)
        p.setPen(QPen(border_c, 1.2))
        p.drawRoundedRect(0.6, 0.6, bw - 1.2, bh - 1.2, 6, 6)
        p.fillRect(1, 6, 3, bh - 12, accent)

        cx, cy = 20, bh / 2
        p.setPen(QPen(accent, 1.8))
        p.drawArc(int(cx - 8), int(cy - 8), 16, 16, int(math.degrees(self._phase * 1.4) * 16), 220 * 16)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(235, 252, 255, 230))
        r_dot = 2.4 + (self._level * 1.8 if self._state == AssistantState.LISTENING else math.sin(self._phase) * 0.4)
        p.drawEllipse(QPointF(cx, cy), r_dot, r_dot)

        p.setFont(QFont("Consolas", 10, QFont.Weight.Bold))
        p.setPen(QColor("#e8fdff"))
        p.drawText(36, 0, bw - 42, bh, Qt.AlignmentFlag.AlignVCenter, "N.O.V.A.")
        p.end()


class _StatsPillOverlay(QWidget):
    """Tiny click-through top-right resource monitor strip."""

    _CELL_W = 62
    _HEIGHT = 40

    def __init__(self) -> None:
        super().__init__(None)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowTransparentForInput
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)

        self._stats = {
            "cpu_percent": 0,
            "ram_percent": 0,
            "disk_percent": 0,
            "volume_percent": None,
            "battery_percent": None,
        }
        self._items_cache = self._build_items()
        self.setFixedSize(len(self._items_cache) * self._CELL_W + 18, self._HEIGHT)

    def _build_items(self) -> list[tuple[str, float, str]]:
        items = [
            ("CPU", float(self._stats.get("cpu_percent") or 0), "#00f0ff"),
            ("MEM", float(self._stats.get("ram_percent") or 0), "#38bdf8"),
        ]
        gpu = self._stats.get("gpu_percent")
        if gpu is not None:
            temp = self._stats.get("gpu_temp")
            lbl = f"G{int(temp)}°" if temp is not None else "GPU"
            items.append((lbl, float(gpu), "#a78bfa"))
        items.append(("DSK", float(self._stats.get("disk_percent") or 0), "#818cf8"))
        vol = self._stats.get("volume_percent")
        if vol is not None:
            items.append(("VOL", 0.0 if self._stats.get("volume_muted") else float(vol), "#00ffaa"))
        batt = self._stats.get("battery_percent")
        if batt is not None:
            items.append(("PWR", float(batt), "#ffb703"))
        return items

    def update_stats(self, data: dict) -> bool:
        """Update stats; return True if pill width changed."""
        self._stats = data or self._stats
        self._items_cache = self._build_items()
        target_w = len(self._items_cache) * self._CELL_W + 18
        resized = target_w != self.width()
        if resized:
            self.setFixedSize(target_w, self._HEIGHT)
        if self.isVisible():
            self.update()
        return resized

    def showEvent(self, event) -> None:  # type: ignore[override]
        super().showEvent(event)
        _apply_win32_overlay_styles(self, click_through=True)

    def paintEvent(self, event) -> None:  # type: ignore[override]
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)

        sw, sh = self.width(), self.height()
        p.setBrush(QColor(3, 12, 26, 200))
        p.setPen(QPen(QColor(0, 240, 255, 140), 1.2))
        p.drawRoundedRect(0.6, 0.6, sw - 1.2, sh - 1.2, 6, 6)

        for idx, (lbl, pct, col_hex) in enumerate(self._items_cache):
            ox = 10 + idx * self._CELL_W
            p.setFont(QFont("Consolas", 7, QFont.Weight.Bold))
            p.setPen(QColor("#7dd3fc"))
            p.drawText(ox, 4, self._CELL_W - 8, 12, Qt.AlignmentFlag.AlignLeft, f"{lbl} {int(pct)}%")
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(0, 229, 255, 35))
            p.drawRoundedRect(ox, 23, self._CELL_W - 12, 5, 2, 2)
            fill_w = max(2, int((self._CELL_W - 12) * max(0.0, min(100.0, pct)) / 100.0))
            p.setBrush(QColor(col_hex))
            p.drawRoundedRect(ox, 23, fill_w, 5, 2, 2)

        p.end()


class _SubtitlePillOverlay(QWidget):
    """Compact auto-fading click-through transcript/subtitle pill near bottom-center."""

    _MAX_W = 560
    _HEIGHT = 44

    def __init__(self) -> None:
        super().__init__(None)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowTransparentForInput
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self._text = ""
        self._opacity = 1.0
        self._fade_ticks = 0
        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.timeout.connect(self._start_fade)
        self._fade_timer = QTimer(self)
        self._fade_timer.setInterval(40)
        self._fade_timer.timeout.connect(self._fade_step)
        self.setFixedSize(self._MAX_W, self._HEIGHT)

    def showEvent(self, event) -> None:  # type: ignore[override]
        super().showEvent(event)
        _apply_win32_overlay_styles(self, click_through=True)

    def show_message(self, text: str, seconds: float = 5.5) -> None:
        clean = " ".join((text or "").strip().split())
        if not clean:
            return
        if len(clean) > 96:
            clean = clean[:93].rstrip() + "…"
        self._text = clean
        self._opacity = 1.0
        self._fade_timer.stop()
        font = QFont("Consolas", 10, QFont.Weight.DemiBold)
        self.setFont(font)
        est_w = max(180, min(self._MAX_W, self.fontMetrics().horizontalAdvance(clean) + 42))
        self.setFixedSize(est_w, self._HEIGHT)
        screen = QApplication.primaryScreen()
        if screen is not None:
            geom = screen.availableGeometry() or screen.geometry()
            self.move(geom.left() + (geom.width() - est_w) // 2, geom.bottom() - self._HEIGHT - 28)
        self.show()
        _apply_win32_overlay_styles(self, click_through=True)
        self.update()
        self._hide_timer.start(max(1200, int(seconds * 1000)))

    def _start_fade(self) -> None:
        self._fade_ticks = 12
        self._fade_timer.start()

    def _fade_step(self) -> None:
        self._fade_ticks -= 1
        self._opacity = max(0.0, self._fade_ticks / 12.0)
        if self._fade_ticks <= 0:
            self._fade_timer.stop()
            self.hide()
        else:
            self.update()

    def paintEvent(self, event) -> None:  # type: ignore[override]
        if not self._text:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setOpacity(self._opacity)
        w, h = self.width(), self.height()
        p.setBrush(QColor(3, 12, 26, 215))
        p.setPen(QPen(QColor(0, 240, 255, 160), 1.2))
        p.drawRoundedRect(0.6, 0.6, w - 1.2, h - 1.2, 18, 18)
        p.setFont(QFont("Consolas", 10, QFont.Weight.DemiBold))
        p.setPen(QColor("#e8fdff"))
        p.drawText(16, 0, w - 32, h, Qt.AlignmentFlag.AlignCenter, self._text)
        p.end()


class _NowPlayingPillOverlay(QWidget):
    """Compact click-through bottom-left track badge (auto-hides when nothing is playing)."""

    _WIDTH = 260
    _HEIGHT = 44

    def __init__(self) -> None:
        super().__init__(None)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowTransparentForInput
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setFixedSize(self._WIDTH, self._HEIGHT)
        self._title = ""
        self._artist = ""

    def showEvent(self, event) -> None:  # type: ignore[override]
        super().showEvent(event)
        _apply_win32_overlay_styles(self, click_through=True)

    def update_track(self, title: str, artist: str = "", playing: bool = True) -> None:
        clean_title = (title or "").strip()
        if not clean_title or not playing:
            self.hide()
            return
        self._title = clean_title[:32] + ("…" if len(clean_title) > 32 else "")
        self._artist = (artist or "").strip()[:34]
        screen = QApplication.primaryScreen()
        if screen is not None:
            geom = screen.availableGeometry() or screen.geometry()
            self.move(geom.left() + _PAD, geom.bottom() - self._HEIGHT - _PAD)
        if not self.isVisible():
            self.show()
            _apply_win32_overlay_styles(self, click_through=True)
        self.update()

    def paintEvent(self, event) -> None:  # type: ignore[override]
        if not self._title:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        p.setBrush(QColor(3, 12, 26, 208))
        p.setPen(QPen(QColor(0, 255, 170, 145), 1.2))
        p.drawRoundedRect(0.6, 0.6, w - 1.2, h - 1.2, 8, 8)
        p.fillRect(1, 7, 3, h - 14, QColor("#00ffaa"))
        p.setFont(QFont("Consolas", 8, QFont.Weight.Bold))
        p.setPen(QColor("#e8fdff"))
        p.drawText(12, 6, w - 22, 16, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, f"♪ {self._title}")
        p.setFont(QFont("Consolas", 7))
        p.setPen(QColor("#7dd3fc"))
        p.drawText(12, 22, w - 22, 14, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, self._artist or "PLAYING")
        p.end()


class StarkHudOverlay(QObject):
    """Lightweight floating corner HUD overlay: N.O.V.A. pill + resource monitor + active STOP pill only.

    Uses independent compact pill windows instead of a full-screen window so it behaves like a true
    non-intrusive desktop/game overlay (100% click-through outside STOP, never in Alt-Tab/taskbar).
    """

    stop_requested = Signal()

    def __init__(self) -> None:
        super().__init__(None)
        self._visible = False
        self._state = AssistantState.WAKE_LISTENING
        self._task_active = False

        self._brand_pill = _BrandPillOverlay()
        self._stats_pill = _StatsPillOverlay()
        self._stop_pill = _OverlayStopPill()
        self._subtitle_pill = _SubtitlePillOverlay()
        self._now_playing_pill = _NowPlayingPillOverlay()
        self._stop_pill.clicked.connect(self.stop_requested.emit)

        self._timer = QTimer(self)
        self._timer.setInterval(45)
        self._timer.timeout.connect(self._tick)

    def _screen_rect(self):
        screen = QApplication.primaryScreen()
        if screen is None:
            return None
        return screen.availableGeometry() or screen.geometry()

    def _position_pills(self) -> None:
        geom = self._screen_rect()
        if geom is None:
            return
        self._brand_pill.move(geom.left() + _PAD, geom.top() + _PAD)
        self._stats_pill.move(geom.right() - self._stats_pill.width() - _PAD + 1, geom.top() + _PAD)
        cx = geom.left() + geom.width() // 2
        self._stop_pill.move(cx - self._stop_pill.width() // 2, geom.top() + _PAD)

    def isVisible(self) -> bool:
        return self._visible

    def show_overlay(self) -> None:
        self._visible = True
        self._position_pills()
        self._brand_pill.show()
        self._stats_pill.show()
        _apply_win32_overlay_styles(self._brand_pill, click_through=True)
        _apply_win32_overlay_styles(self._stats_pill, click_through=True)
        self._timer.start()
        self._sync_stop_pill()

    def hide_overlay(self) -> None:
        self._visible = False
        self._timer.stop()
        self._stop_pill.hide()
        self._brand_pill.hide()
        self._stats_pill.hide()
        self._subtitle_pill.hide()
        self._now_playing_pill.hide()

    def set_state(self, state: AssistantState) -> None:
        self._state = state
        self._brand_pill._state = state
        self._sync_stop_pill()
        if self._visible:
            self._brand_pill.update()

    def set_task_active(self, active: bool) -> None:
        self._task_active = bool(active)
        self._sync_stop_pill()

    def _sync_stop_pill(self) -> None:
        should_show = self._visible and (
            self._task_active
            or self._state
            in {
                AssistantState.LISTENING,
                AssistantState.TRANSCRIBING,
                AssistantState.THINKING,
                AssistantState.ACTING,
                AssistantState.SPEAKING,
            }
        )
        if should_show:
            self._position_pills()
            self._stop_pill.show()
            _apply_win32_overlay_styles(self._stop_pill, click_through=False)
        else:
            self._stop_pill.hide()

    def set_level(self, level: float) -> None:
        self._brand_pill._level = max(0.0, min(1.0, float(level)))

    def set_stats(self, data: dict) -> None:
        resized = self._stats_pill.update_stats(data)
        if resized and self._visible:
            self._position_pills()

    def show_subtitle(self, text: str, seconds: float = 5.5) -> None:
        if self._visible:
            self._subtitle_pill.show_message(text, seconds=seconds)

    def set_now_playing(self, title: str, artist: str = "", playing: bool = True) -> None:
        if self._visible:
            self._now_playing_pill.update_track(title, artist, playing)
        else:
            self._now_playing_pill.hide()

    def _tick(self) -> None:
        self._brand_pill._phase = (self._brand_pill._phase + 0.08) % (math.tau * 200)
        self._brand_pill.update()
