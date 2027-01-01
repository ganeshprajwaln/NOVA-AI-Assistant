from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QKeyEvent, QPainter, QPen
from PySide6.QtWidgets import QApplication, QHBoxLayout, QLabel, QLineEdit, QWidget

from jarvis.ui.hud_overlay import _apply_win32_overlay_styles


class QuickCommandBar(QWidget):
    """Spotlight-style floating command palette triggered via Alt+Space."""

    command_submitted = Signal(str)

    def __init__(self) -> None:
        super().__init__(None)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setFixedSize(560, 58)

        lay = QHBoxLayout(self)
        lay.setContentsMargins(18, 10, 18, 10)
        lay.setSpacing(10)

        tag = QLabel("N.O.V.A.")
        tag.setStyleSheet(
            "color: #00f0ff; font-family: Consolas, monospace; font-size: 11px; "
            "font-weight: 800; letter-spacing: 2px;"
        )
        lay.addWidget(tag)

        self.input = QLineEdit()
        self.input.setPlaceholderText("Ask or command anything… (e.g. '5m timer', 'now playing', 'wake gaming pc')")
        self.input.setStyleSheet(
            """
            QLineEdit {
                background: transparent;
                border: none;
                color: #ecfeff;
                font-family: Consolas, monospace;
                font-size: 13px;
                selection-background-color: #00b8d9;
            }
            """
        )
        self.input.returnPressed.connect(self._submit)
        lay.addWidget(self.input, 1)

        hint = QLabel("ESC")
        hint.setStyleSheet(
            "color: #64748b; font-family: Consolas, monospace; font-size: 9px; "
            "border: 1px solid #334155; border-radius: 4px; padding: 2px 5px;"
        )
        lay.addWidget(hint)

    def paintEvent(self, event) -> None:  # type: ignore[override]
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        p.setBrush(QColor(4, 14, 28, 240))
        p.setPen(QPen(QColor(0, 240, 255, 195), 1.5))
        p.drawRoundedRect(1, 1, w - 2, h - 2, 14, 14)
        p.end()

    def toggle(self) -> None:
        if self.isVisible():
            self.hide()
            return
        screen = QApplication.primaryScreen()
        if screen is not None:
            geom = screen.availableGeometry() or screen.geometry()
            self.move(
                geom.left() + (geom.width() - self.width()) // 2,
                geom.top() + int(geom.height() * 0.24),
            )
        self.input.clear()
        self.show()
        self.raise_()
        self.activateWindow()
        self.input.setFocus()

    def _submit(self) -> None:
        txt = self.input.text().strip()
        self.hide()
        if txt:
            self.command_submitted.emit(txt)

    def keyPressEvent(self, event: QKeyEvent) -> None:  # type: ignore[override]
        if event.key() == Qt.Key.Key_Escape:
            self.hide()
            return
        super().keyPressEvent(event)
