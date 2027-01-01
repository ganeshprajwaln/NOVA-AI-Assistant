from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from jarvis.config import JarvisConfig
from jarvis.core.gemini_client import GeminiClient


class FirstRunSetupDialog(QDialog):
    """Clean first-run setup wizard so new users enter their OWN API key (zero secrets shipped)."""

    def __init__(self, config: JarvisConfig, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.config = config
        self.setWindowTitle("N.O.V.A. — Initial Setup")
        self.setModal(True)
        self.setFixedWidth(480)
        self.setStyleSheet(
            """
            QDialog { background-color: #040b16; color: #e8fdff; border: 1px solid rgba(0,240,255,140); }
            QLabel { color: #bae6fd; font-size: 12px; }
            QLineEdit, QComboBox {
                background-color: #07152a; color: #ffffff; border: 1px solid rgba(0,240,255,100);
                border-radius: 6px; padding: 8px 10px; font-size: 13px;
            }
            QPushButton {
                background-color: rgba(0,240,255,28); color: #a5f3fc; border: 1px solid rgba(0,240,255,120);
                border-radius: 6px; padding: 8px 16px; font-family: Consolas, monospace; font-weight: 700;
            }
            QPushButton:hover { background-color: rgba(0,240,255,65); color: white; }
            QPushButton#StartBtn { background-color: #00d4ff; color: #03101d; border-color: #00f0ff; }
            """
        )

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 22, 24, 22)
        root.setSpacing(14)

        badge = QLabel("▸ INITIALIZATION PROTOCOL")
        badge.setStyleSheet("color: #00f0ff; font-family: Consolas, monospace; font-size: 10px; font-weight: 800; letter-spacing: 2px;")
        root.addWidget(badge)

        title = QLabel("Welcome to N.O.V.A.")
        title.setStyleSheet("color: #ffffff; font-size: 20px; font-weight: 800;")
        root.addWidget(title)

        desc = QLabel(
            "Enter your own free <b>Gemini API key</b> from "
            "<a href='https://aistudio.google.com/apikey' style='color:#00f0ff;'>aistudio.google.com/apikey</a> "
            "to power reasoning &amp; screen vision, or switch to offline local Ollama.<br>"
            "<i>Your key is stored locally on your PC only.</i>"
        )
        desc.setWordWrap(True)
        desc.setOpenExternalLinks(True)
        root.addWidget(desc)

        form = QFormLayout()
        form.setSpacing(10)

        self.mode_combo = QComboBox()
        self.mode_combo.addItem("Gemini API (Recommended — smartest & fastest)", "gemini")
        self.mode_combo.addItem("Ollama (100% Offline Local)", "ollama")
        form.addRow("AI Brain:", self.mode_combo)

        self.key_edit = QLineEdit()
        self.key_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.key_edit.setPlaceholderText("Paste your Gemini API key here...")
        form.addRow("Gemini Key:", self.key_edit)

        self.name_edit = QLineEdit(self.config.user_title or "sir")
        form.addRow("Address me as:", self.name_edit)
        root.addLayout(form)

        self.status_lbl = QLabel("")
        self.status_lbl.setStyleSheet("color: #00ffaa; font-family: Consolas, monospace; font-size: 11px;")
        root.addWidget(self.status_lbl)

        btns = QHBoxLayout()
        test_btn = QPushButton("TEST KEY")
        test_btn.clicked.connect(self._test_key)
        offline_btn = QPushButton("SKIP / OFFLINE")
        offline_btn.clicked.connect(self._skip_offline)
        start_btn = QPushButton("ACTIVATE")
        start_btn.setObjectName("StartBtn")
        start_btn.clicked.connect(self._activate)
        btns.addWidget(test_btn)
        btns.addStretch()
        btns.addWidget(offline_btn)
        btns.addWidget(start_btn)
        root.addLayout(btns)

    def _test_key(self) -> None:
        key = self.key_edit.text().strip()
        if not key:
            QMessageBox.information(self, "API Key", "Paste your Gemini API key first.")
            return
        try:
            gc = GeminiClient(key, self.config.gemini_model)
            reply = gc.test_connection()
            self.config.gemini_model = gc.model
            self.status_lbl.setText(f"✓ Connected ({gc.model}): {reply}")
        except Exception as exc:
            QMessageBox.warning(self, "Key Test Failed", str(exc))

    def _skip_offline(self) -> None:
        self.config.ai_provider = "ollama"
        self.config.user_title = self.name_edit.text().strip() or "sir"
        self.config.save()
        self.accept()

    def _activate(self) -> None:
        provider = str(self.mode_combo.currentData() or "gemini")
        key = self.key_edit.text().strip()
        if provider == "gemini" and not key:
            QMessageBox.information(
                self,
                "Gemini API Key Required",
                "Paste your Gemini API key, or click 'SKIP / OFFLINE' to use local Ollama.",
            )
            return
        self.config.ai_provider = provider
        self.config.gemini_api_key = key
        self.config.user_title = self.name_edit.text().strip() or "sir"
        self.config.save()
        self.accept()
