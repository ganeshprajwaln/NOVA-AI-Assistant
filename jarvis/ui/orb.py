from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF, QRadialGradient
from PySide6.QtWidgets import QWidget

from jarvis.state import AssistantState

_STATE_COLORS = {
    AssistantState.IDLE: (QColor("#00f0ff"), QColor("#0284c7")),
    AssistantState.WAKE_LISTENING: (QColor("#00f0ff"), QColor("#0369a1")),
    AssistantState.LISTENING: (QColor("#00ffaa"), QColor("#059669")),
    AssistantState.TRANSCRIBING: (QColor("#38bdf8"), QColor("#2563eb")),
    AssistantState.THINKING: (QColor("#ffb703"), QColor("#f59e0b")),
    AssistantState.ACTING: (QColor("#a78bfa"), QColor("#6366f1")),
    AssistantState.SPEAKING: (QColor("#7dd3fc"), QColor("#00f0ff")),
    AssistantState.ERROR: (QColor("#ff3b5c"), QColor("#be123c")),
}


class ArcOrbWidget(QWidget):
    """Sci-fi centerpiece TRON / Stark Arc-Reactor core with flanking wing lines & audio waveform halo."""

    clicked = Signal()

    def __init__(self, parent: QWidget | None = None, compact: bool = False) -> None:
        super().__init__(parent)
        self._compact = compact
        if compact:
            self.setFixedSize(76, 76)
        else:
            self.setMinimumSize(300, 290)
            self.setMaximumSize(460, 420)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("Click core to speak (Push-to-Talk)")

        self._state = AssistantState.IDLE
        self._phase = 0.0
        self._level = 0.0
        self._smooth_level = 0.0

        self._timer = QTimer(self)
        self._timer.setInterval(28)  # ~36 FPS silky sci-fi rotation
        self._timer.timeout.connect(self._tick)
        self._timer.start()

    def set_state(self, state: AssistantState) -> None:
        self._state = state
        self.update()

    def set_level(self, level: float) -> None:
        self._level = max(0.0, min(1.0, float(level)))

    def mousePressEvent(self, event) -> None:  # type: ignore[override]
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
        super().mousePressEvent(event)

    def _tick(self) -> None:
        speed = {
            AssistantState.IDLE: 0.020,
            AssistantState.WAKE_LISTENING: 0.026,
            AssistantState.LISTENING: 0.078,
            AssistantState.TRANSCRIBING: 0.098,
            AssistantState.THINKING: 0.125,
            AssistantState.ACTING: 0.148,
            AssistantState.SPEAKING: 0.092,
            AssistantState.ERROR: 0.04,
        }.get(self._state, 0.026)
        self._phase = (self._phase + speed) % (math.tau * 200)
        self._smooth_level += (self._level - self._smooth_level) * 0.28
        self.update()

    def paintEvent(self, event) -> None:  # type: ignore[override]
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)

        w, h = self.width(), self.height()
        cx, cy = w / 2.0, h / 2.0
        base_r = min(w, h) * (0.44 if self._compact else 0.41)
        primary, secondary = _STATE_COLORS.get(self._state, (QColor("#00f0ff"), QColor("#0284c7")))

        breath = 0.04 * math.sin(self._phase * 2.1)
        if self._state == AssistantState.SPEAKING:
            energy = 0.10 + 0.12 * abs(math.sin(self._phase * 3.8))
        elif self._state == AssistantState.LISTENING:
            energy = 0.06 + self._smooth_level * 0.22
        elif self._state == AssistantState.THINKING:
            energy = 0.07 + 0.06 * abs(math.sin(self._phase * 2.7))
        else:
            energy = breath + self._smooth_level * 0.06

        rot_deg = math.degrees(self._phase)

        # 1. Atmospheric reactor bloom
        bloom = QRadialGradient(QPointF(cx, cy), base_r * (1.36 + energy * 0.55))
        g0 = QColor(primary)
        g0.setAlpha(95)
        g1 = QColor(secondary)
        g1.setAlpha(30)
        bloom.setColorAt(0.0, g0)
        bloom.setColorAt(0.52, g1)
        bloom.setColorAt(1.0, QColor(0, 0, 0, 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(bloom)
        p.drawEllipse(QPointF(cx, cy), base_r * (1.36 + energy * 0.55), base_r * (1.36 + energy * 0.55))

        # 2. Flanking TRON sci-fi horizon wing lines (centerpiece mode only)
        if not self._compact:
            wc = QColor(primary)
            wc.setAlpha(110)
            p.setPen(QPen(wc, 1.3))
            p.drawLine(QPointF(8, cy), QPointF(cx - base_r * 1.12, cy))
            p.drawLine(QPointF(cx + base_r * 1.12, cy), QPointF(w - 8, cy))
            wc2 = QColor(primary)
            wc2.setAlpha(55)
            p.setPen(QPen(wc2, 1.0))
            p.drawLine(QPointF(26, cy - 12), QPointF(cx - base_r * 1.18, cy - 12))
            p.drawLine(QPointF(cx + base_r * 1.18, cy + 12), QPointF(w - 26, cy + 12))

            # Subtle vertical crosshair ticks
            p.drawLine(QPointF(cx, cy - base_r * 1.24), QPointF(cx, cy - base_r * 1.10))
            p.drawLine(QPointF(cx, cy + base_r * 1.10), QPointF(cx, cy + base_r * 1.24))

            # 3. Outer continuous TRON ring + 48-tick precision dial
            c_ring = QColor(primary)
            c_ring.setAlpha(165)
            p.setPen(QPen(c_ring, 1.6))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(QPointF(cx, cy), base_r * 1.07, base_r * 1.07)

            for i in range(48):
                ang = math.radians(i * 7.5 + rot_deg * 0.16)
                major = (i % 4 == 0)
                r0 = base_r * (0.98 if major else 1.01)
                r1 = base_r * 1.06
                col = QColor(primary)
                col.setAlpha(175 if major else 58)
                p.setPen(QPen(col, 1.6 if major else 0.9))
                p.drawLine(
                    QPointF(cx + math.cos(ang) * r0, cy + math.sin(ang) * r0),
                    QPointF(cx + math.cos(ang) * r1, cy + math.sin(ang) * r1),
                )

            # 4. 56-bar reactive audio waveform halo
            num_bars = 56
            for i in range(num_bars):
                ang = math.radians(i * (360 / num_bars) - rot_deg * 0.30)
                if self._state == AssistantState.SPEAKING:
                    wave = abs(math.sin(self._phase * 4.2 + i * 0.50)) * 0.14
                    wave += abs(math.cos(self._phase * 2.5 - i * 0.85)) * 0.08
                elif self._state == AssistantState.LISTENING:
                    wave = (0.04 + self._smooth_level * 0.24) * abs(math.sin(self._phase * 3.0 + i * 0.7))
                elif self._state in {AssistantState.THINKING, AssistantState.ACTING}:
                    wave = 0.07 * abs(math.sin(self._phase * 3.6 + i * 0.35))
                else:
                    wave = 0.018 + 0.015 * math.sin(self._phase * 1.4 + i * 0.5)
                r0 = base_r * 0.88
                r1 = base_r * (0.89 + wave)
                col = QColor(primary)
                col.setAlpha(int(130 + min(125, wave * 700)))
                p.setPen(QPen(col, 1.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                p.drawLine(
                    QPointF(cx + math.cos(ang) * r0, cy + math.sin(ang) * r0),
                    QPointF(cx + math.cos(ang) * r1, cy + math.sin(ang) * r1),
                )

        # 5. Outer counter-rotating TRON disc blade arcs
        outer_r = base_r * 0.84
        outer_rect = QRectF(cx - outer_r, cy - outer_r, outer_r * 2, outer_r * 2)
        p.setPen(QPen(QColor(primary.red(), primary.green(), primary.blue(), 230), 3.6 if not self._compact else 1.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap))
        for i in range(4):
            p.drawArc(outer_rect, int((rot_deg * 0.95 + i * 90) * 16), 54 * 16)

        # 6. Inner fine counter-rotating arc ring
        mid_r = base_r * 0.69
        mid_rect = QRectF(cx - mid_r, cy - mid_r, mid_r * 2, mid_r * 2)
        p.setPen(QPen(QColor(secondary.red(), secondary.green(), secondary.blue(), 200), 2.1 if not self._compact else 1.6))
        for i in range(6):
            p.drawArc(mid_rect, int((-rot_deg * 1.55 + i * 60) * 16), 34 * 16)

        # 7. Orbiting diamond telemetry nodes
        for i in range(3):
            ang = math.radians(rot_deg * 0.65 + i * 120)
            nx = cx + math.cos(ang) * (base_r * 0.765)
            ny = cy + math.sin(ang) * (base_r * 0.765)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(238, 253, 255, 240))
            d = 3.6 if not self._compact else 1.9
            p.drawPolygon(QPolygonF([QPointF(nx, ny - d), QPointF(nx + d, ny), QPointF(nx, ny + d), QPointF(nx - d, ny)]))

        # 8. Core glowing energy sphere
        core_r = base_r * (0.47 + energy * 0.36)
        core = QRadialGradient(QPointF(cx, cy), core_r * 1.25)
        core.setColorAt(0.0, QColor(245, 254, 255, 250))
        c1 = QColor(primary)
        c1.setAlpha(228)
        c2 = QColor(secondary)
        c2.setAlpha(115)
        core.setColorAt(0.42, c1)
        core.setColorAt(0.86, c2)
        core.setColorAt(1.0, QColor(secondary.red(), secondary.green(), secondary.blue(), 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(core)
        p.drawEllipse(QPointF(cx, cy), core_r, core_r)

        # 9. Inner Stark triangular coil
        tri_r = core_r * 0.56
        tri_pts = []
        for i in range(3):
            ang = math.radians(90 + i * 120 + rot_deg * 0.30)
            tri_pts.append(QPointF(cx + math.cos(ang) * tri_r, cy + math.sin(ang) * tri_r))
        p.setPen(QPen(QColor(255, 255, 255, 225), 1.8 if not self._compact else 1.2))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPolygon(QPolygonF(tri_pts))

        # 10. Inner containment ring
        p.setPen(QPen(QColor(224, 252, 255, 200), 1.3))
        p.drawEllipse(QPointF(cx, cy), core_r * 0.72, core_r * 0.72)

        p.end()
