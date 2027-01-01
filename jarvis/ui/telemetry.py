from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QProgressBar, QVBoxLayout, QWidget


class _GaugeRow(QWidget):
    def __init__(self, label: str, accent: str = "#00e5ff") -> None:
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 2, 0, 2)
        layout.setSpacing(2)

        top = QHBoxLayout()
        self.name_lbl = QLabel(label)
        self.name_lbl.setStyleSheet(
            "color: #67e8f9; font-family: Consolas, monospace; font-size: 10px; font-weight: 700; letter-spacing: 1px;"
        )
        self.val_lbl = QLabel("--")
        self.val_lbl.setStyleSheet(
            "color: #e0faff; font-family: Consolas, monospace; font-size: 10px; font-weight: 700;"
        )
        top.addWidget(self.name_lbl)
        top.addStretch()
        top.addWidget(self.val_lbl)
        layout.addLayout(top)

        self.bar = QProgressBar()
        self.bar.setRange(0, 100)
        self.bar.setValue(0)
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(4)
        self.bar.setStyleSheet(
            f"""
            QProgressBar {{
                background-color: rgba(14, 165, 233, 28);
                border: none;
                border-radius: 2px;
            }}
            QProgressBar::chunk {{
                background-color: {accent};
                border-radius: 2px;
            }}
            """
        )
        layout.addWidget(self.bar)

    def set_reading(self, percent: int, text: str) -> None:
        self.bar.setValue(max(0, min(100, int(percent))))
        self.val_lbl.setText(text)


class TelemetryPanel(QFrame):
    """Stark holographic monospace PC telemetry panel with cyan corner brackets."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("TelemetryCard")
        self.setStyleSheet(
            """
            QFrame#TelemetryCard {
                background-color: rgba(6, 15, 30, 210);
                border: 1px solid rgba(0, 229, 255, 55);
                border-radius: 6px;
            }
            """
        )
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 9, 12, 9)
        layout.setSpacing(5)

        header = QLabel("▸ SYSTEM DIAGNOSTICS")
        header.setAlignment(Qt.AlignmentFlag.AlignLeft)
        header.setStyleSheet(
            "color: #00e5ff; font-family: Consolas, monospace; font-size: 9px; font-weight: 700; letter-spacing: 1.8px;"
        )
        layout.addWidget(header)

        self.cpu = _GaugeRow("CPU", "#00e5ff")
        self.ram = _GaugeRow("MEM", "#38bdf8")
        self.disk = _GaugeRow("DSK", "#818cf8")
        self.volume = _GaugeRow("VOL", "#00ffa3")
        self.battery = _GaugeRow("PWR", "#ffb703")
        for row in (self.cpu, self.ram, self.disk, self.volume, self.battery):
            layout.addWidget(row)

    def paintEvent(self, event) -> None:  # type: ignore[override]
        super().paintEvent(event)
        p = QPainter(self)
        p.setPen(QPen(QColor(0, 229, 255, 190), 1.6))
        w, h = self.width(), self.height()
        l = 10
        # Crisp HUD corner reticles
        p.drawLine(0, 0, l, 0); p.drawLine(0, 0, 0, l)
        p.drawLine(w - l, 0, w, 0); p.drawLine(w - 1, 0, w - 1, l)
        p.drawLine(0, h - 1, l, h - 1); p.drawLine(0, h - l, 0, h)
        p.drawLine(w - l, h - 1, w, h - 1); p.drawLine(w - 1, h - l, w - 1, h)
        p.end()

    def update_stats(self, data: dict) -> None:
        cpu = float(data.get("cpu_percent") or 0)
        self.cpu.set_reading(int(cpu), f"{cpu:.0f}%")

        ram = float(data.get("ram_percent") or 0)
        self.ram.set_reading(int(ram), f"{data.get('ram_used_gb', 0)}/{data.get('ram_total_gb', 0)}G")

        disk = float(data.get("disk_percent") or 0)
        self.disk.set_reading(int(disk), f"{data.get('disk_free_gb', 0):.0f}G FREE")

        vol = data.get("volume_percent")
        muted = data.get("volume_muted")
        if vol is not None:
            self.volume.set_reading(0 if muted else int(vol), "MUTED" if muted else f"{vol}%")
        else:
            self.volume.set_reading(0, "N/A")

        batt = data.get("battery_percent")
        if batt is not None:
            plugged = "⚡" if data.get("battery_plugged") else ""
            self.battery.setVisible(True)
            self.battery.set_reading(int(batt), f"{batt}%{plugged}")
        else:
            self.battery.setVisible(False)
