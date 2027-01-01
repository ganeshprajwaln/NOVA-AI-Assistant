from __future__ import annotations

import collections
import threading
import time
from typing import Callable, Deque, List, Optional

import numpy as np

from jarvis.config import JarvisConfig

SAMPLE_RATE = 16000


class SpeechToText:
    """Offline microphone recorder with pre-roll VAD, auto-gain, and faster-whisper transcription."""

    def __init__(self, config: JarvisConfig) -> None:
        self.config = config
        self._model = None
        self._model_size_loaded = ""
        self._model_lock = threading.Lock()
        self._cancel_event = threading.Event()
        self._finish_event = threading.Event()

    def update_config(self, config: JarvisConfig) -> None:
        self.config = config

    def cancel_recording(self) -> None:
        self._cancel_event.set()

    def finish_recording_now(self) -> None:
        """Stop capturing immediately and transcribe what was already heard (for hold-to-talk release)."""
        self._finish_event.set()

    def _ensure_model(self, on_status: Optional[Callable[[str], None]] = None):
        with self._model_lock:
            target_size = self.config.stt_model_size
            if self._model is not None and self._model_size_loaded == target_size:
                return self._model

            if on_status:
                on_status(f"Loading speech model ({target_size})...")
            from faster_whisper import WhisperModel

            # CPU int8 keeps RTX 3050 VRAM completely free for Ollama + vision models
            self._model = WhisperModel(target_size, device="cpu", compute_type="int8")
            self._model_size_loaded = target_size
            return self._model

    def preload(self, on_status: Optional[Callable[[str], None]] = None) -> None:
        try:
            self._ensure_model(on_status)
        except Exception:
            pass

    def record_utterance(
        self,
        on_level: Optional[Callable[[float], None]] = None,
        initial_timeout: float = 5.0,
    ) -> Optional[np.ndarray]:
        import sounddevice as sd

        self._cancel_event.clear()
        self._finish_event.clear()
        block_size = 1024
        pre_roll: Deque[np.ndarray] = collections.deque(maxlen=7)  # ~0.45s before speech starts
        chunks: List[np.ndarray] = []
        max_blocks = int(SAMPLE_RATE * max(3.0, self.config.stt_max_seconds) / block_size)
        silence_blocks_needed = max(6, int(SAMPLE_RATE * self.config.stt_silence_seconds / block_size))
        grace_blocks = int(SAMPLE_RATE * 1.2 / block_size)
        threshold = float(self.config.stt_silence_threshold)

        heard_speech = False
        silent_blocks = 0
        start_time = time.monotonic()

        with sd.InputStream(
            samplerate=SAMPLE_RATE,
            channels=1,
            dtype="float32",
            blocksize=block_size,
        ) as stream:
            for idx in range(max_blocks):
                if self._cancel_event.is_set():
                    return None
                if self._finish_event.is_set():
                    break
                data, _ = stream.read(block_size)
                mono = data[:, 0].copy()

                rms = float(np.sqrt(np.mean(np.square(mono))))
                if on_level:
                    on_level(min(1.0, rms * 14.0))

                if not heard_speech:
                    pre_roll.append(mono)
                    if rms >= threshold:
                        heard_speech = True
                        silent_blocks = 0
                        # Include pre-roll so the first syllable is never clipped!
                        chunks.extend(pre_roll)
                        pre_roll.clear()
                    elif idx > grace_blocks and (time.monotonic() - start_time) > float(initial_timeout):
                        break
                else:
                    chunks.append(mono)
                    if rms >= threshold:
                        silent_blocks = 0
                    else:
                        silent_blocks += 1
                    if silent_blocks >= silence_blocks_needed:
                        break

        if on_level:
            on_level(0.0)

        if not chunks or not heard_speech:
            return None

        audio = np.concatenate(chunks, axis=0)
        # Gentle automatic gain normalization for quiet USB mics (prevents clipping, max 4x boost)
        peak = float(np.max(np.abs(audio)))
        if 0.01 < peak < 0.75:
            gain = min(4.0, 0.85 / peak)
            audio = np.clip(audio * gain, -1.0, 1.0)
        return audio

    def transcribe(
        self,
        audio: np.ndarray,
        on_status: Optional[Callable[[str], None]] = None,
    ) -> str:
        model = self._ensure_model(on_status)
        segments, _ = model.transcribe(
            audio,
            language="en",
            beam_size=1,
            best_of=1,
            vad_filter=True,
            condition_on_previous_text=False,
            without_timestamps=True,
            initial_prompt="Open Chrome, YouTube, Discord, Spotify, Settings, Notepad, VS Code.",
        )
        return " ".join(seg.text.strip() for seg in segments).strip()

    def listen_and_transcribe(
        self,
        on_level: Optional[Callable[[float], None]] = None,
        on_status: Optional[Callable[[str], None]] = None,
        initial_timeout: float = 5.0,
    ) -> str:
        audio = self.record_utterance(on_level=on_level, initial_timeout=initial_timeout)
        if audio is None or audio.size < int(SAMPLE_RATE * 0.25):
            return ""
        if on_status:
            on_status("transcribing")
        return self.transcribe(audio, on_status=on_status)
