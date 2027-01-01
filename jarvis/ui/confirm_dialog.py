from __future__ import annotations

import json
import threading
import time
from typing import Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from jarvis.voice.tts import TextToSpeech
from jarvis.voice.wake_word import VOSK_MODEL_DIR

_YES_PHRASES = {
    "yes",
    "yeah",
    "yep",
    "sure",
    "ok",
    "okay",
    "confirm",
    "proceed",
    "go ahead",
    "do it",
    "approve",
    "show it",
    "show overlay",
}
_NO_PHRASES = {
    "no",
    "nope",
    "nah",
    "cancel",
    "stop",
    "abort",
    "never mind",
    "negative",
    "don't",
    "no overlay",
}
_GRAMMAR_DISTRACTORS = [
    "the",
    "and",
    "what",
    "wait",
    "this",
    "that",
    "here",
    "there",
    "oh",
    "hey",
    "nova",
    "[unk]",
]


def parse_confirmation_intent(text: str) -> Optional[bool]:
    """Return True for clear affirmative, False for clear negative, None otherwise."""
    clean = " ".join((text or "").lower().strip(".,!? ").split())
    if not clean:
        return None
    if clean in _YES_PHRASES:
        return True
    if clean in _NO_PHRASES:
        return False
    tokens = set(clean.split())
    # Multi-word phrases check
    for phrase in ("go ahead", "do it"):
        if phrase in clean:
            return True
    for phrase in ("never mind",):
        if phrase in clean:
            return False
    yes_hit = bool(tokens & {"yes", "yeah", "yep", "sure", "ok", "okay", "confirm", "proceed", "approve"})
    no_hit = bool(tokens & {"no", "nope", "nah", "cancel", "stop", "abort", "negative", "don't"})
    if yes_hit and not no_hit:
        return True
    if no_hit and not yes_hit:
        return False
    return None


class ConfirmActionDialog(QDialog):
    """Sleek safety confirmation dialog with simultaneous voice prompt + Yes/No listener."""

    voice_status = Signal(str)
    voice_decided = Signal(bool, str)

    def __init__(
        self,
        action_name: str,
        message: str,
        parent: QWidget | None = None,
        tts: Optional[TextToSpeech] = None,
        vosk_model=None,
        ask_by_voice: bool = True,
        listen_timeout: float = 14.0,
        badge_text: str = "SAFETY CONFIRMATION",
        title_text: Optional[str] = None,
        yes_label: str = "Proceed (Yes)",
        no_label: str = "Cancel (No)",
        accent_color: str = "#fb7185",
        confirm_bg: str = "#e11d48",
        confirm_hover: str = "#f43f5e",
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"NOVA — {title_text or 'Confirm Action'}")
        self.setModal(True)
        self.setWindowFlags(self.windowFlags() | Qt.WindowType.WindowStaysOnTopHint)
        self.setFixedWidth(420)

        self._tts = tts
        self._vosk_model = vosk_model
        self._ask_by_voice = bool(ask_by_voice and tts is not None)
        self._listen_timeout = listen_timeout
        self._cancel_event = threading.Event()
        self._decided = False

        self.setStyleSheet(
            f"""
            QDialog {{
                background-color: #0b1220;
                color: #e2e8f0;
                border: 1px solid #334155;
            }}
            QLabel {{ color: #e2e8f0; }}
            QPushButton {{
                padding: 8px 18px;
                border-radius: 8px;
                font-weight: 600;
                font-size: 13px;
            }}
            QPushButton#CancelBtn {{
                background-color: #1e293b;
                color: #cbd5e1;
                border: 1px solid #334155;
            }}
            QPushButton#CancelBtn:hover {{ background-color: #334155; }}
            QPushButton#ConfirmBtn {{
                background-color: {confirm_bg};
                color: white;
                border: none;
            }}
            QPushButton#ConfirmBtn:hover {{ background-color: {confirm_hover}; }}
            """
        )

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(12)

        badge = QLabel(badge_text)
        badge.setStyleSheet(f"color: {accent_color}; font-size: 10px; font-weight: 700; letter-spacing: 1.5px;")
        layout.addWidget(badge)

        title = QLabel(title_text or action_name.replace("_", " ").title())
        title.setStyleSheet("font-size: 16px; font-weight: 700; color: #f8fafc;")
        layout.addWidget(title)

        body = QLabel(message)
        body.setWordWrap(True)
        body.setStyleSheet("font-size: 13px; color: #cbd5e1;")
        layout.addWidget(body)

        self.voice_lbl = QLabel("")
        self.voice_lbl.setWordWrap(True)
        self.voice_lbl.setStyleSheet(
            "color: #38bdf8; font-size: 12px; font-weight: 600; "
            "background-color: #0f172a; border: 1px solid #1e293b; border-radius: 8px; padding: 6px 10px;"
        )
        self.voice_lbl.setVisible(self._ask_by_voice)
        layout.addWidget(self.voice_lbl)

        btns = QHBoxLayout()
        btns.addStretch()
        cancel_btn = QPushButton(no_label)
        cancel_btn.setObjectName("CancelBtn")
        cancel_btn.clicked.connect(self._manual_cancel)
        confirm_btn = QPushButton(yes_label)
        confirm_btn.setObjectName("ConfirmBtn")
        confirm_btn.clicked.connect(self._manual_accept)
        btns.addWidget(cancel_btn)
        btns.addWidget(confirm_btn)
        layout.addLayout(btns)

        self.voice_status.connect(self.voice_lbl.setText)
        self.voice_decided.connect(self._on_voice_decided)
        self.finished.connect(self._cleanup_voice)

        if self._ask_by_voice:
            spoken = message
            self.voice_lbl.setText("Asking aloud...")
            threading.Thread(target=self._voice_flow, args=(spoken,), daemon=True).start()

    def _manual_accept(self) -> None:
        self._decided = True
        self._cancel_event.set()
        self.accept()

    def _manual_cancel(self) -> None:
        self._decided = True
        self._cancel_event.set()
        self.reject()

    def _on_voice_decided(self, approved: bool, heard: str) -> None:
        if self._decided:
            return
        self._decided = True
        self._cancel_event.set()
        self.voice_lbl.setText(f"Heard '{heard}' — {'Proceeding' if approved else 'Cancelling'}...")
        if approved:
            self.accept()
        else:
            self.reject()

    def _cleanup_voice(self) -> None:
        self._cancel_event.set()

    def _load_model(self):
        if self._vosk_model is not None:
            return self._vosk_model
        if not VOSK_MODEL_DIR.exists():
            return None
        try:
            from vosk import Model, SetLogLevel

            SetLogLevel(-1)
            return Model(str(VOSK_MODEL_DIR))
        except Exception:
            return None

    def _voice_flow(self, spoken_prompt: str) -> None:
        # 1. Speak the confirmation question first so mic doesn't hear NOVA's own voice
        if self._tts is not None:
            self._tts.speak_and_wait(spoken_prompt, cancel_event=self._cancel_event, timeout=12.0)

        if self._cancel_event.is_set():
            return

        # Small tail delay so room echo/SAPI buffer finishes cleanly
        time.sleep(0.18)
        if self._cancel_event.is_set():
            return

        model = self._load_model()
        if model is None:
            self.voice_status.emit("Click Proceed or Cancel (voice model unavailable)")
            return

        try:
            import sounddevice as sd
            from vosk import KaldiRecognizer

            grammar = json.dumps(sorted(_YES_PHRASES | _NO_PHRASES) + _GRAMMAR_DISTRACTORS)
            recognizer = KaldiRecognizer(model, 16000, grammar)
            self.voice_status.emit("🎤 Listening: say 'Yes' to proceed or 'No' to cancel...")

            deadline = time.monotonic() + self._listen_timeout
            last_partial_decision: Optional[bool] = None
            partial_hits = 0

            with sd.InputStream(samplerate=16000, channels=1, dtype="int16", blocksize=2000) as stream:
                while not self._cancel_event.is_set() and time.monotonic() < deadline:
                    data, _ = stream.read(2000)
                    raw = data[:, 0].tobytes()

                    if recognizer.AcceptWaveform(raw):
                        text = str(json.loads(recognizer.Result() or "{}").get("text", ""))
                        decision = parse_confirmation_intent(text)
                        if decision is not None:
                            self.voice_decided.emit(decision, text)
                            return
                        last_partial_decision = None
                        partial_hits = 0
                    else:
                        partial = str(json.loads(recognizer.PartialResult() or "{}").get("partial", ""))
                        decision = parse_confirmation_intent(partial)
                        if decision is not None:
                            if decision == last_partial_decision:
                                partial_hits += 1
                            else:
                                last_partial_decision = decision
                                partial_hits = 1
                            # 2 consecutive agreeing frames (~250 ms) = snappy & resistant to noise
                            if partial_hits >= 2:
                                self.voice_decided.emit(decision, partial)
                                return
                        else:
                            last_partial_decision = None
                            partial_hits = 0

            if not self._cancel_event.is_set():
                self.voice_status.emit("No voice reply heard — click Proceed or Cancel")
        except Exception as exc:
            if not self._cancel_event.is_set():
                self.voice_status.emit(f"Mic unavailable ({exc}) — click Proceed or Cancel")
