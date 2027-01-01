from __future__ import annotations

import io
import json
import threading
import time
import zipfile
from pathlib import Path
from typing import Callable, List, Optional

import numpy as np

from jarvis.config import DATA_DIR

SAMPLE_RATE = 16000
CHUNK_SIZE = 2000  # 125 ms frame for responsive low-CPU streaming
VOSK_MODEL_NAME = "vosk-model-small-en-us-0.15"
VOSK_MODEL_URL = f"https://alphacephei.com/vosk/models/{VOSK_MODEL_NAME}.zip"
VOSK_MODEL_DIR = DATA_DIR / "models" / VOSK_MODEL_NAME

# Balanced phonetic distractors (enough to block normal speech without stealing "nova")
_DISTRACTORS = [
    "over", "never", "however", "another", "cover", "water", "number", "under",
    "know", "no", "now", "not", "nothing", "nobody", "normal", "go", "so", "oh",
    "more", "okay", "hello", "hey", "hi", "yes", "yeah", "nope", "open", "close",
    "what", "that", "this", "there", "here", "stop", "start", "play", "mute",
]

# Conversational RMS floor (filters silent room hum without forcing you to shout)
_MIN_WAKE_RMS = 0.010
WAKE_LOG_PATH = DATA_DIR / "wake_debug.log"


def _log_wake(msg: str) -> None:
    try:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        with open(WAKE_LOG_PATH, "a", encoding="utf-8") as f:
            f.write(f"[{time.strftime('%H:%M:%S')}] {msg}\n")
    except Exception:
        pass


def _build_grammar(phrase: str) -> List[str]:
    clean = " ".join((phrase or "nova").strip().lower().split())
    if not clean:
        clean = "nova"
    items = [clean, f"hey {clean}"]
    for d in _DISTRACTORS:
        if d != clean and d not in items:
            items.append(d)
    items.append("[unk]")
    return items


class WakeWordListener:
    """Offline custom wake-word detector using Vosk grammar mode with confidence & energy gating."""

    def __init__(
        self,
        phrase: str = "nova",
        threshold: float = 0.72,
        on_wake: Optional[Callable[[], None]] = None,
        on_status: Optional[Callable[[str], None]] = None,
        on_level: Optional[Callable[[float], None]] = None,
        speaker_lock=None,
        speaker_lock_enabled: bool = False,
    ) -> None:
        self.phrase = (phrase or "nova").strip().lower()
        self.threshold = float(threshold)
        self.on_wake = on_wake or (lambda: None)
        self.on_status = on_status
        self.on_level = on_level
        self.speaker_lock = speaker_lock
        self.speaker_lock_enabled = bool(speaker_lock_enabled)

        self._stop_event = threading.Event()
        self._paused = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._vosk_model = None
        self.available = False
        self.last_error = ""

    def get_model(self):
        return self._vosk_model

    def set_phrase(self, phrase: str) -> None:
        self.phrase = (phrase or "nova").strip().lower()

    def set_threshold(self, threshold: float) -> None:
        self.threshold = max(0.30, min(0.95, float(threshold)))

    def set_speaker_lock(self, enabled: bool) -> None:
        self.speaker_lock_enabled = bool(enabled)

    def pause(self) -> None:
        self._paused.set()

    def resume(self) -> None:
        self._paused.clear()

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._paused.clear()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.0)
        self._thread = None

    def _emit_status(self, text: str) -> None:
        if self.on_status:
            self.on_status(text)

    def _ensure_vosk_model(self) -> Path:
        if VOSK_MODEL_DIR.exists():
            return VOSK_MODEL_DIR
        self._emit_status(f"Downloading offline wake word model for '{self.phrase.upper()}'...")
        import requests

        try:
            import truststore

            truststore.inject_into_ssl()
        except Exception:
            pass

        VOSK_MODEL_DIR.parent.mkdir(parents=True, exist_ok=True)
        resp = requests.get(VOSK_MODEL_URL, timeout=180)
        resp.raise_for_status()
        with zipfile.ZipFile(io.BytesIO(resp.content)) as zf:
            zf.extractall(VOSK_MODEL_DIR.parent)
        return VOSK_MODEL_DIR

    def _check_final_result(self, parsed: dict) -> bool:
        """Accept only exact phrase matches with sufficient Vosk per-word confidence."""
        text = " ".join(str(parsed.get("text", "")).lower().split())
        if not text:
            return False
        target = " ".join(self.phrase.lower().split())
        # Must strictly be "<phrase>" or "hey <phrase>" (not random extra words)
        if text not in {target, f"hey {target}"}:
            return False

        words = parsed.get("result") or []
        if not words:
            return False
        target_tokens = set(target.split())
        matched_confs = [float(w.get("conf", 0.0)) for w in words if str(w.get("word", "")).lower() in target_tokens]
        if not matched_confs:
            return False
        min_conf = min(matched_confs)
        required = max(0.40, self.threshold - 0.12) if text.startswith("hey ") else self.threshold
        _log_wake(f"final text={text!r} conf={min_conf:.2f} req={required:.2f}")
        return min_conf >= required

    def _run(self) -> None:
        try:
            import sounddevice as sd
            from vosk import KaldiRecognizer, Model, SetLogLevel

            SetLogLevel(-1)
        except Exception as exc:
            self.available = False
            self.last_error = f"Wake word library unavailable: {exc}"
            self._emit_status(self.last_error)
            return

        try:
            model_path = self._ensure_vosk_model()
            model = Model(str(model_path))
            self._vosk_model = model
            self.available = True
            self.last_error = ""
        except Exception as exc:
            self.available = False
            self.last_error = f"Wake word model failed: {exc}"
            self._emit_status(self.last_error)
            return

        label = self.phrase.title()
        self._emit_status(f"Wake word ready: say '{label}' or 'Hey {label}'")
        last_trigger = 0.0
        active_phrase = self.phrase
        recognizer = KaldiRecognizer(model, SAMPLE_RATE, json.dumps(_build_grammar(active_phrase)))
        recognizer.SetWords(True)

        while not self._stop_event.is_set():
            if self._paused.is_set():
                time.sleep(0.1)
                continue
            if self.phrase != active_phrase:
                active_phrase = self.phrase
                recognizer = KaldiRecognizer(model, SAMPLE_RATE, json.dumps(_build_grammar(active_phrase)))
                recognizer.SetWords(True)
                label = active_phrase.title()
                self._emit_status(f"Wake word ready: say '{label}' or 'Hey {label}'")

            try:
                with sd.InputStream(
                    samplerate=SAMPLE_RATE,
                    channels=1,
                    dtype="int16",
                    blocksize=CHUNK_SIZE,
                ) as stream:
                    recognizer.Reset()
                    recent_loud = 0
                    partial_hits = 0
                    audio_ring: List[np.ndarray] = []
                    target_exact = {" ".join(active_phrase.lower().split()), f"hey {' '.join(active_phrase.lower().split())}"}
                    while not self._stop_event.is_set() and not self._paused.is_set():
                        if self.phrase != active_phrase:
                            break
                        data, _ = stream.read(CHUNK_SIZE)
                        pcm = data[:, 0]
                        audio_ring.append(pcm.copy())
                        if len(audio_ring) > 12:  # ~1.5s rolling buffer for voice lock
                            audio_ring.pop(0)
                        rms = float(np.sqrt(np.mean(np.square(pcm.astype(np.float32) / 32768.0))))
                        if self.on_level:
                            self.on_level(min(1.0, rms * 8.0))
                        if rms >= _MIN_WAKE_RMS:
                            recent_loud = 10  # remember speech for ~1.25s
                        elif recent_loud > 0:
                            recent_loud -= 1

                        raw_bytes = pcm.tobytes()
                        triggered = False
                        if recognizer.AcceptWaveform(raw_bytes):
                            parsed = json.loads(recognizer.Result() or "{}")
                            partial_hits = 0
                            if recent_loud > 0 and self._check_final_result(parsed):
                                triggered = True
                        else:
                            partial = " ".join(str(json.loads(recognizer.PartialResult() or "{}").get("partial", "")).lower().split())
                            if partial in target_exact and recent_loud > 0:
                                partial_hits += 1
                                # 2 consecutive agreeing frames (~250ms) = snappy wake without single-frame flicker!
                                if partial_hits >= 2:
                                    _log_wake(f"partial match={partial!r} hits={partial_hits} rms={rms:.3f}")
                                    triggered = True
                            else:
                                partial_hits = 0

                        now = time.monotonic()
                        if triggered and (now - last_trigger) > 2.2:
                            if self.speaker_lock_enabled and self.speaker_lock is not None and self.speaker_lock.is_enrolled():
                                sample = np.concatenate(audio_ring) if audio_ring else pcm
                                ok, score = self.speaker_lock.verify_audio(sample, sr=SAMPLE_RATE)
                                _log_wake(f"voice_lock ok={ok} score={score:.2f} thr={self.speaker_lock.threshold:.2f}")
                                if not ok:
                                    partial_hits = 0
                                    recognizer.Reset()
                                    continue
                            last_trigger = now
                            partial_hits = 0
                            recognizer.Reset()
                            self.on_wake()
                            self._paused.set()
                            break
            except Exception as exc:
                self.last_error = str(exc)
                self._emit_status(f"Microphone error: {exc}")
                time.sleep(1.5)
