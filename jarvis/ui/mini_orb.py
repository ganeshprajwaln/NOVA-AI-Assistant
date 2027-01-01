from __future__ import annotations

from PySide6.QtCore import QPoint, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QHBoxLayout, QLabel, QWidget

from jarvis.state import AssistantState
from jarvis.ui.orb import ArcOrbWidget


class MiniOrbOverlay(QWidget):
    """Draggable always-on-top mini Arc Reactor pill for floating Jarvis HUD mode."""

    restore_requested = Signal()
    talk_requested = Signal()

    def __init__(self) -> None:
        super().__init__(None)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setFixedSize(210, 88)
        self._drag_pos: QPoint | None = None

        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 6, 16, 6)
        layout.setSpacing(8)

        self.orb = ArcOrbWidget(compact=True)
        self.orb.clicked.connect(self.talk_requested.emit)
        layout.addWidget(self.orb)

        self.label = QLabel("N.O.V.A.\nREADY")
        self.label.setStyleSheet(
            "color: #a5f3fc; font-family: Consolas, monospace; font-size: 11px; font-weight: 700; letter-spacing: 1px;"
        )
        layout.addWidget(self.label, 1)
        self.setToolTip("Click orb to speak · Double-click pill to open full HUD · Drag to move")

    def set_state(self, state: AssistantState) -> None:
        self.orb.set_state(state)
        short = {
            AssistantState.IDLE: "STANDBY",
            AssistantState.WAKE_LISTENING: "LISTENING",
            AssistantState.LISTENING: "HEARING…",
            AssistantState.TRANSCRIBING: "DECODING",
            AssistantState.THINKING: "ANALYZING",
            AssistantState.ACTING: "EXECUTING",
            AssistantState.SPEAKING: "SPEAKING",
            AssistantState.ERROR: "FAULT",
        }.get(state, "READY")
        self.label.setText(f"N.O.V.A.\n{short}")

    def set_level(self, level: float) -> None:
        self.orb.set_level(level)

    def paintEvent(self, event) -> None:  # type: ignore[override]
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setBrush(QColor(4, 12, 24, 215))
        p.setPen(QPen(QColor(0, 229, 255, 165), 1.4))
        p.drawRoundedRect(self.rect().adjusted(2, 2, -2, -2), 40, 40)
        p.end()

    def mousePressEvent(self, event) -> None:  # type: ignore[override]
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_pos = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:  # type: ignore[override]
        if self._drag_pos is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag_pos)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # type: ignore[override]
        self._drag_pos = None
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event) -> None:  # type: ignore[override]
        self.restore_requested.emit()
        super().mouseDoubleClickEvent(event)
