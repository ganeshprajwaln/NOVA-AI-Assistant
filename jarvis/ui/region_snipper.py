from __future__ import annotations

import io
from typing import Optional

from PySide6.QtCore import QPoint, QRect, Qt, Signal
from PySide6.QtGui import QColor, QKeyEvent, QPainter, QPen
from PySide6.QtWidgets import QApplication, QWidget

from jarvis.tools.vision import _fast_grab_rgb


class RegionSnipper(QWidget):
    """Drag-to-snip overlay (Ctrl+Shift+S): captures a cropped screen region at full sharpness."""

    region_captured = Signal(bytes)

    def __init__(self) -> None:
        super().__init__(None)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setCursor(Qt.CursorShape.CrossCursor)
        self._start: Optional[QPoint] = None
        self._end: Optional[QPoint] = None
        self._base_img = None

    def start_snip(self) -> None:
        screen = QApplication.primaryScreen()
        if screen is None:
            return
        self._start = None
        self._end = None
        try:
            self._base_img = _fast_grab_rgb()
        except Exception:
            self._base_img = None
        self.setGeometry(screen.geometry())
        self.show()
        self.raise_()
        self.activateWindow()

    def paintEvent(self, event) -> None:  # type: ignore[override]
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(2, 8, 18, 95))
        if self._start and self._end:
            rect = QRect(self._start, self._end).normalized()
            p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Clear)
            p.fillRect(rect, Qt.GlobalColor.transparent)
            p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
            p.setPen(QPen(QColor("#00f0ff"), 2.0))
            p.drawRect(rect)
            p.setPen(QColor("#e8fdff"))
            p.drawText(rect.left() + 6, max(16, rect.top() - 6), f"{rect.width()}×{rect.height()} — Release to ask N.O.V.A.")
        else:
            p.setPen(QColor("#a5f3fc"))
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignHCenter, "\nDrag to select a region · ESC to cancel")
        p.end()

    def mousePressEvent(self, event) -> None:  # type: ignore[override]
        if event.button() == Qt.MouseButton.LeftButton:
            self._start = event.position().toPoint()
            self._end = self._start
            self.update()
        elif event.button() == Qt.MouseButton.RightButton:
            self.hide()

    def mouseMoveEvent(self, event) -> None:  # type: ignore[override]
        if self._start is not None:
            self._end = event.position().toPoint()
            self.update()

    def mouseReleaseEvent(self, event) -> None:  # type: ignore[override]
        if event.button() != Qt.MouseButton.LeftButton or self._start is None:
            return
        end = event.position().toPoint()
        rect = QRect(self._start, end).normalized()
        self.hide()
        if rect.width() < 12 or rect.height() < 12:
            return
        try:
            img = self._base_img if self._base_img is not None else _fast_grab_rgb()
            dpr_x = img.width / max(1, self.width())
            dpr_y = img.height / max(1, self.height())
            crop = img.crop(
                (
                    max(0, int(rect.left() * dpr_x)),
                    max(0, int(rect.top() * dpr_y)),
                    min(img.width, int(rect.right() * dpr_x)),
                    min(img.height, int(rect.bottom() * dpr_y)),
                )
            )
            buf = io.BytesIO()
            crop.convert("RGB").save(buf, format="JPEG", quality=92)
            self.region_captured.emit(buf.getvalue())
        except Exception:
            pass
        finally:
            self._base_img = None

    def keyPressEvent(self, event: QKeyEvent) -> None:  # type: ignore[override]
        if event.key() == Qt.Key.Key_Escape:
            self._base_img = None
            self.hide()
            return
        super().keyPressEvent(event)
