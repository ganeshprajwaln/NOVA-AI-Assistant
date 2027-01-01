from __future__ import annotations

import json
import math
import time
from typing import Dict, List, Optional

from PySide6.QtCore import QPoint, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QApplication, QMenu, QWidget

from jarvis.config import DATA_DIR
from jarvis.tools.productivity import ProductivityManager
from jarvis.ui.hud_overlay import _apply_win32_overlay_styles

POS_PATH = DATA_DIR / "timer_overlay_pos.json"

_WIDTH = 216
_ROW_H = 48
_GAP = 6
_PAD = 16


def format_digital(seconds: float) -> str:
    """Format seconds as crisp digital MM:SS or HH:MM:SS."""
    secs = max(0, int(math.ceil(seconds)))
    h, rem = divmod(secs, 3600)
    m, s = divmod(rem, 60)
    if h > 0:
        return f"{h:02d}:{m:02d}:{s:02d}"
    return f"{m:02d}:{s:02d}"


def format_stopwatch(seconds: float) -> str:
    """Format elapsed seconds as MM:SS.d or HH:MM:SS."""
    secs = max(0.0, float(seconds))
    h, rem = divmod(int(secs), 3600)
    m, s = divmod(rem, 60)
    if h > 0:
        return f"{h:02d}:{m:02d}:{s:02d}"
    tenths = int((secs - int(secs)) * 10)
    return f"{m:02d}:{s:02d}.{tenths}"


def _accent_for_remaining(rem: float) -> QColor:
    if rem <= 10:
        return QColor("#ff3b5c")
    if rem <= 60:
        return QColor("#ffb703")
    return QColor("#00f0ff")


class TimerOverlay(QWidget):
    """Compact draggable sci-fi digital overlay for timers, Pomodoro focus mode, and stopwatch."""

    hide_timer_requested = Signal(str)
    cancel_timer_requested = Signal(str)

    def __init__(self, productivity: ProductivityManager) -> None:
        super().__init__(None)
        self.productivity = productivity
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setMouseTracking(True)
        self.setToolTip("Drag to move · Click × to hide overlay · Right-click for options")

        self._rows: List[Dict[str, object]] = []
        self._drag_pos: Optional[QPoint] = None
        self._hover_close_idx: int = -1
        self._custom_pos: Optional[QPoint] = self._load_pos()
        self._pulse_phase = 0.0

        self._timer = QTimer(self)
        self._timer.setInterval(200)
        self._timer.timeout.connect(self._tick)

    def _load_pos(self) -> Optional[QPoint]:
        try:
            if POS_PATH.exists():
                data = json.loads(POS_PATH.read_text(encoding="utf-8"))
                if isinstance(data, dict) and "x" in data and "y" in data:
                    return QPoint(int(data["x"]), int(data["y"]))
        except Exception:
            pass
        return None

    def _save_pos(self, pos: QPoint) -> None:
        try:
            DATA_DIR.mkdir(parents=True, exist_ok=True)
            POS_PATH.write_text(json.dumps({"x": pos.x(), "y": pos.y()}), encoding="utf-8")
        except Exception:
            pass

    def _default_pos(self) -> QPoint:
        screen = QApplication.primaryScreen()
        if screen is None:
            return QPoint(1200, 72)
        geom = screen.availableGeometry() or screen.geometry()
        return QPoint(geom.right() - _WIDTH - _PAD + 1, geom.top() + 66)

    def _clamp_pos(self, pos: QPoint) -> QPoint:
        screen = QApplication.primaryScreen()
        if screen is None:
            return pos
        geom = screen.availableGeometry() or screen.geometry()
        x = max(geom.left() + 4, min(pos.x(), geom.right() - self.width() - 4))
        y = max(geom.top() + 4, min(pos.y(), geom.bottom() - self.height() - 4))
        return QPoint(x, y)

    def _collect_rows(self) -> List[Dict[str, object]]:
        rows: List[Dict[str, object]] = []
        pomo = self.productivity.get_pomodoro_state()
        if pomo and pomo.get("show_overlay", True):
            rows.append({"kind": "pomodoro", **pomo})
        sw = self.productivity.get_stopwatch_state()
        if sw and sw.get("show_overlay", True):
            rows.append({"kind": "stopwatch", **sw})
        for t in self.productivity.active_timers(overlay_only=True):
            rows.append({"kind": "timer", **t})
        return rows

    def showEvent(self, event) -> None:  # type: ignore[override]
        super().showEvent(event)
        _apply_win32_overlay_styles(self, click_through=False)

    def refresh(self) -> None:
        """Sync overlay rows from persisted timers, Pomodoro focus state, and stopwatch."""
        rows = self._collect_rows()
        self._rows = rows
        if not rows:
            self._timer.stop()
            self.hide()
            return

        total_h = len(rows) * _ROW_H + max(0, len(rows) - 1) * _GAP
        self.setFixedSize(_WIDTH, total_h)
        target = self._custom_pos if self._custom_pos is not None else self._default_pos()
        self.move(self._clamp_pos(target))
        if not self.isVisible():
            self.show()
            _apply_win32_overlay_styles(self, click_through=False)
        if not self._timer.isActive():
            self._timer.start()
        self.update()

    def shutdown(self) -> None:
        """Hide cleanly on app exit without clearing persisted show_overlay flags."""
        self._timer.stop()
        self.hide()

    def _tick(self) -> None:
        self._pulse_phase = (self._pulse_phase + 0.35) % (math.tau * 20)
        rows = self._collect_rows()
        self._rows = rows
        if not rows:
            self._timer.stop()
            self.hide()
            return
        expected_h = len(rows) * _ROW_H + max(0, len(rows) - 1) * _GAP
        if expected_h != self.height():
            self.setFixedSize(_WIDTH, expected_h)
            target = self._custom_pos if self._custom_pos is not None else self._default_pos()
            self.move(self._clamp_pos(target))
        self.update()

    def _row_at(self, pos: QPoint) -> int:
        stride = _ROW_H + _GAP
        idx = pos.y() // stride
        if 0 <= idx < len(self._rows):
            local_y = pos.y() - idx * stride
            if local_y <= _ROW_H:
                return idx
        return -1

    def _close_hit(self, pos: QPoint) -> int:
        idx = self._row_at(pos)
        if idx < 0:
            return -1
        y0 = idx * (_ROW_H + _GAP)
        if pos.x() >= _WIDTH - 22 and y0 <= pos.y() <= y0 + 20:
            return idx
        return -1

    def paintEvent(self, event) -> None:  # type: ignore[override]
        if not self._rows:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)

        now_ts = time.time()
        for idx, row in enumerate(self._rows):
            y0 = idx * (_ROW_H + _GAP)
            kind = str(row.get("kind", "timer"))

            if kind == "pomodoro":
                phase = str(row.get("phase", "focus")).upper()
                cycles = int(row.get("cycles_done", 0))
                rem = max(0.0, float(row.get("due_ts", 0)) - now_ts)
                dur = max(1.0, float(row.get("duration_seconds") or 1.0))
                pct = max(0.0, min(1.0, rem / dur))
                label = f"{phase} · #{cycles + 1}" if phase == "FOCUS" else f"BREAK · #{cycles}"
                clock_str = format_digital(rem)
                accent = QColor("#a78bfa") if phase == "FOCUS" else QColor("#00ffaa")
                if rem <= 10:
                    accent = QColor("#ff3b5c")
            elif kind == "stopwatch":
                elapsed = float(row.get("elapsed", 0.0))
                running = bool(row.get("running", False))
                label = str(row.get("label") or "STOPWATCH").strip().upper()
                if not running:
                    label = f"{label[:8]} PAUSE"
                elif len(label) > 14:
                    label = label[:13] + "…"
                clock_str = format_stopwatch(elapsed)
                pct = (elapsed % 60.0) / 60.0
                accent = QColor("#38bdf8") if running else QColor("#ffb703")
            else:
                rem = max(0.0, float(row.get("due_ts", 0)) - now_ts)
                dur = max(1.0, float(row.get("duration_seconds") or max(rem, 1.0)))
                pct = max(0.0, min(1.0, rem / dur))
                label = str(row.get("label") or "TIMER").strip().upper()
                if len(label) > 14:
                    label = label[:13] + "…"
                clock_str = format_digital(rem)
                accent = _accent_for_remaining(rem)

            border_c = QColor(accent)
            if kind != "stopwatch" and float(row.get("due_ts", now_ts + 99)) - now_ts <= 10:
                border_c.setAlpha(int(145 + 95 * (0.5 + 0.5 * math.sin(self._pulse_phase * 2.0))))
            else:
                border_c.setAlpha(175)

            p.setBrush(QColor(3, 12, 26, 218))
            p.setPen(QPen(border_c, 1.2))
            p.drawRoundedRect(0.6, y0 + 0.6, _WIDTH - 1.2, _ROW_H - 1.2, 7, 7)

            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(accent)
            p.drawRoundedRect(1, y0 + 7, 3, _ROW_H - 14, 1.5, 1.5)

            p.setFont(QFont("Consolas", 7, QFont.Weight.Bold))
            p.setPen(QColor("#7dd3fc"))
            p.drawText(11, y0 + 7, _WIDTH - 36, 14, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, label)

            close_c = QColor("#ff6b81") if self._hover_close_idx == idx else QColor(148, 163, 184, 140)
            p.setFont(QFont("Consolas", 9, QFont.Weight.Bold))
            p.setPen(close_c)
            p.drawText(_WIDTH - 20, y0 + 2, 16, 16, Qt.AlignmentFlag.AlignCenter, "×")

            p.setFont(QFont("Consolas", 15, QFont.Weight.Bold))
            p.setPen(QColor("#e8fdff"))
            p.drawText(11, y0 + 17, _WIDTH - 24, 22, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, clock_str)

            bar_x, bar_y, bar_w, bar_h = 11, y0 + _ROW_H - 8, _WIDTH - 22, 3
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(0, 229, 255, 35))
            p.drawRoundedRect(bar_x, bar_y, bar_w, bar_h, 1.5, 1.5)
            fill_w = max(2, int(bar_w * pct)) if pct > 0 else 0
            if fill_w:
                p.setBrush(accent)
                p.drawRoundedRect(bar_x, bar_y, fill_w, bar_h, 1.5, 1.5)

        p.end()

    def mousePressEvent(self, event) -> None:  # type: ignore[override]
        pos = event.position().toPoint()
        if event.button() == Qt.MouseButton.LeftButton:
            hit = self._close_hit(pos)
            if hit >= 0:
                row = self._rows[hit]
                kind = str(row.get("kind", "timer"))
                if kind == "pomodoro":
                    self.productivity.set_extra_overlay("pomodoro", False)
                elif kind == "stopwatch":
                    self.productivity.set_extra_overlay("stopwatch", False)
                else:
                    tid = str(row.get("id", ""))
                    if tid:
                        self.hide_timer_requested.emit(tid)
                return
            self._drag_pos = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:  # type: ignore[override]
        pos = event.position().toPoint()
        if self._drag_pos is not None and event.buttons() & Qt.MouseButton.LeftButton:
            new_pos = self._clamp_pos(event.globalPosition().toPoint() - self._drag_pos)
            self.move(new_pos)
            self._custom_pos = new_pos
        else:
            hit = self._close_hit(pos)
            if hit != self._hover_close_idx:
                self._hover_close_idx = hit
                self.setCursor(
                    Qt.CursorShape.PointingHandCursor if hit >= 0 else Qt.CursorShape.SizeAllCursor
                )
                self.update()
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # type: ignore[override]
        if self._drag_pos is not None:
            self._drag_pos = None
            if self._custom_pos is not None:
                self._save_pos(self._custom_pos)
        super().mouseReleaseEvent(event)

    def leaveEvent(self, event) -> None:  # type: ignore[override]
        if self._hover_close_idx != -1:
            self._hover_close_idx = -1
            self.update()
        super().leaveEvent(event)

    def contextMenuEvent(self, event) -> None:  # type: ignore[override]
        idx = self._row_at(event.pos())
        if idx < 0:
            return
        row = self._rows[idx]
        kind = str(row.get("kind", "timer"))
        menu = QMenu(self)
        menu.setStyleSheet(
            """
            QMenu { background-color: #061224; color: #dff8ff; border: 1px solid rgba(0,229,255,110); padding: 4px; }
            QMenu::item { padding: 6px 14px; border-radius: 4px; font-family: Consolas, monospace; font-size: 11px; }
            QMenu::item:selected { background-color: #00b8d9; color: #03101d; }
            """
        )
        if kind == "pomodoro":
            act_hide = menu.addAction("Hide Focus overlay (keep running)")
            act_stop = menu.addAction("Stop Focus mode")
            chosen = menu.exec(event.globalPos())
            if chosen == act_hide:
                self.productivity.set_extra_overlay("pomodoro", False)
            elif chosen == act_stop:
                self.productivity.stop_pomodoro()
        elif kind == "stopwatch":
            running = bool(row.get("running", False))
            act_toggle = menu.addAction("Pause Stopwatch" if running else "Resume Stopwatch")
            act_hide = menu.addAction("Hide Stopwatch overlay")
            act_stop = menu.addAction("Stop & Clear Stopwatch")
            chosen = menu.exec(event.globalPos())
            if chosen == act_toggle:
                self.productivity.pause_stopwatch() if running else self.productivity.resume_stopwatch()
            elif chosen == act_hide:
                self.productivity.set_extra_overlay("stopwatch", False)
            elif chosen == act_stop:
                self.productivity.stop_stopwatch()
        else:
            tid = str(row.get("id", ""))
            label = str(row.get("label", "Timer"))
            if not tid:
                return
            act_hide = menu.addAction(f"Hide '{label}' overlay (keep running)")
            act_cancel = menu.addAction(f"Cancel '{label}' timer")
            chosen = menu.exec(event.globalPos())
            if chosen == act_hide:
                self.hide_timer_requested.emit(tid)
            elif chosen == act_cancel:
                self.cancel_timer_requested.emit(tid)
