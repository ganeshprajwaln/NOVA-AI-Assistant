from __future__ import annotations

import math

from PySide6.QtCore import QPointF, Qt, QTimer, Signal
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


class _OverlayStopPill(QWidget):
    """Compact clickable STOP button shown at top-center only while a task is running."""

    clicked = Signal()

    def __init__(self) -> None:
        super().__init__(None)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setFixedSize(124, 34)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.btn = QPushButton("■  STOP")
        self.btn.setCursor(Qt.CursorShape.PointingHandCursor)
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


class StarkHudOverlay(QWidget):
    """Clean minimal click-through overlay: N.O.V.A. pill + resource monitor + active STOP pill only."""

    stop_requested = Signal()

    def __init__(self) -> None:
        super().__init__(None)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowTransparentForInput
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)

        self._state = AssistantState.WAKE_LISTENING
        self._level = 0.0
        self._phase = 0.0
        self._task_active = False
        self._stats = {
            "cpu_percent": 0,
            "ram_percent": 0,
            "disk_percent": 0,
            "volume_percent": None,
            "battery_percent": None,
        }

        self._stop_pill = _OverlayStopPill()
        self._stop_pill.clicked.connect(self.stop_requested.emit)

        self._timer = QTimer(self)
        self._timer.setInterval(45)
        self._timer.timeout.connect(self._tick)

    def _position_stop_pill(self) -> None:
        geom = self.geometry()
        cx = geom.left() + geom.width() // 2
        self._stop_pill.move(cx - self._stop_pill.width() // 2, geom.top() + 16)

    def show_overlay(self) -> None:
        geom = QApplication.primaryScreen().geometry()
        self.setGeometry(geom)
        self._position_stop_pill()
        self._timer.start()
        self.show()
        self._sync_stop_pill()

    def hide_overlay(self) -> None:
        self._timer.stop()
        self._stop_pill.hide()
        self.hide()

    def set_state(self, state: AssistantState) -> None:
        self._state = state
        self._sync_stop_pill()
        if self.isVisible():
            self.update()

    def set_task_active(self, active: bool) -> None:
        self._task_active = bool(active)
        self._sync_stop_pill()

    def _sync_stop_pill(self) -> None:
        should_show = self.isVisible() and (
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
            self._position_stop_pill()
            self._stop_pill.show()
            self._stop_pill.raise_()
        else:
            self._stop_pill.hide()

    def set_level(self, level: float) -> None:
        self._level = max(0.0, min(1.0, float(level)))

    def set_stats(self, data: dict) -> None:
        self._stats = data or self._stats
        if self.isVisible():
            self.update()

    def show_subtitle(self, text: str, seconds: float = 6.0) -> None:
        pass

    def _tick(self) -> None:
        self._phase = (self._phase + 0.08) % (math.tau * 200)
        self.update()

    def paintEvent(self, event) -> None:  # type: ignore[override]
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)

        w = self.width()
        accent = _STATE_COLOR.get(self._state, QColor("#00f0ff"))
        pad = 16

        # Top-left: compact N.O.V.A. pill
        bx, by, bw, bh = pad, pad, 138, 34
        p.setBrush(QColor(3, 12, 26, 200))
        border_c = QColor(accent)
        border_c.setAlpha(165)
        p.setPen(QPen(border_c, 1.2))
        p.drawRoundedRect(bx, by, bw, bh, 6, 6)
        p.fillRect(bx, by + 6, 3, bh - 12, accent)

        cx, cy = bx + 20, by + bh / 2
        p.setPen(QPen(accent, 1.8))
        p.drawArc(int(cx - 8), int(cy - 8), 16, 16, int(math.degrees(self._phase * 1.4) * 16), 220 * 16)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(235, 252, 255, 230))
        r_dot = 2.4 + (self._level * 1.8 if self._state == AssistantState.LISTENING else math.sin(self._phase) * 0.4)
        p.drawEllipse(QPointF(cx, cy), r_dot, r_dot)

        p.setFont(QFont("Consolas", 10, QFont.Weight.Bold))
        p.setPen(QColor("#e8fdff"))
        p.drawText(bx + 36, by, bw - 42, bh, Qt.AlignmentFlag.AlignVCenter, "N.O.V.A.")

        # Top-right: compact device resource monitor strip with mini-bars
        items = [
            ("CPU", float(self._stats.get("cpu_percent") or 0), "#00f0ff"),
            ("MEM", float(self._stats.get("ram_percent") or 0), "#38bdf8"),
            ("DSK", float(self._stats.get("disk_percent") or 0), "#818cf8"),
        ]
        vol = self._stats.get("volume_percent")
        if vol is not None:
            items.append(("VOL", 0.0 if self._stats.get("volume_muted") else float(vol), "#00ffaa"))
        batt = self._stats.get("battery_percent")
        if batt is not None:
            items.append(("PWR", float(batt), "#ffb703"))

        cell_w = 62
        sw = len(items) * cell_w + 18
        sx, sy = w - pad - sw, pad
        p.setBrush(QColor(3, 12, 26, 200))
        p.setPen(QPen(QColor(0, 240, 255, 140), 1.2))
        p.drawRoundedRect(sx, sy, sw, 40, 6, 6)
        for idx, (lbl, pct, col_hex) in enumerate(items):
            ox = sx + 10 + idx * cell_w
            p.setFont(QFont("Consolas", 7, QFont.Weight.Bold))
            p.setPen(QColor("#7dd3fc"))
            p.drawText(ox, sy + 4, cell_w - 8, 12, Qt.AlignmentFlag.AlignLeft, f"{lbl} {int(pct)}%")
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(0, 229, 255, 35))
            p.drawRoundedRect(ox, sy + 23, cell_w - 12, 5, 2, 2)
            fill_w = max(2, int((cell_w - 12) * max(0.0, min(100.0, pct)) / 100.0))
            p.setBrush(QColor(col_hex))
            p.drawRoundedRect(ox, sy + 23, fill_w, 5, 2, 2)

        p.end()
