from __future__ import annotations

import threading
import time
import wave
from datetime import datetime
from pathlib import Path
from typing import Callable, List, Optional

import numpy as np

from jarvis.config import DATA_DIR

MEETINGS_DIR = DATA_DIR / "meetings"
SAMPLE_RATE = 16000


class MeetingRecorder:
    """Offline meeting/lecture audio recorder with Whisper transcription & AI summary."""

    def __init__(self, stt=None, second_brain=None) -> None:
        self.stt = stt
        self.second_brain = second_brain
        self._recording = False
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._chunks: List[np.ndarray] = []
        self._started_at = 0.0
        self._title = "meeting"

    @property
    def is_recording(self) -> bool:
        return self._recording

    def start(self, title: str = "meeting") -> str:
        if self._recording:
            return "Already recording meeting notes, sir."
        self._title = "".join(c for c in (title or "meeting") if c.isalnum() or c in ("-", "_", " ")).strip() or "meeting"
        self._chunks = []
        self._stop.clear()
        self._recording = True
        self._started_at = time.time()
        self._thread = threading.Thread(target=self._record_loop, daemon=True)
        self._thread.start()
        return f"Recording '{self._title}'. Say 'stop meeting notes' when done."

    def _record_loop(self) -> None:
        try:
            import sounddevice as sd

            with sd.InputStream(samplerate=SAMPLE_RATE, channels=1, dtype="int16", blocksize=4000) as stream:
                while not self._stop.is_set():
                    data, _ = stream.read(4000)
                    self._chunks.append(data[:, 0].copy())
        except Exception:
            self._recording = False

    def stop_and_summarize(self, llm_ask: Optional[Callable[[str], str]] = None) -> str:
        if not self._recording:
            return "No meeting recording is active."
        self._stop.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.0)
        self._recording = False
        if not self._chunks:
            return "Nothing was recorded."

        MEETINGS_DIR.mkdir(parents=True, exist_ok=True)
        ts = datetime.now().strftime("%Y-%m-%d_%H-%M")
        safe_title = self._title.replace(" ", "_")[:32]
        wav_path: Path = MEETINGS_DIR / f"{safe_title}_{ts}.wav"
        md_path: Path = MEETINGS_DIR / f"{safe_title}_{ts}.md"

        pcm = np.concatenate(self._chunks)
        with wave.open(str(wav_path), "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(SAMPLE_RATE)
            wf.writeframes(pcm.tobytes())

        transcript = ""
        try:
            if self.stt is not None:
                audio_f32 = pcm.astype(np.float32) / 32768.0
                model = getattr(self.stt, "_ensure_model", lambda: None)()
                if model is not None:
                    segments, _ = model.transcribe(audio_f32, beam_size=1, vad_filter=True)
                    transcript = " ".join(s.text.strip() for s in segments if s.text.strip()).strip()
        except Exception:
            transcript = ""

        summary = ""
        if transcript and llm_ask is not None:
            try:
                summary = (
                    llm_ask(
                        "Summarize this meeting transcript in 3 short bullet points and list any action items:\n\n"
                        + transcript[:5000]
                    )
                    or ""
                ).strip()
            except Exception:
                summary = ""

        body = [
            f"# {self._title} ({ts})",
            "",
            "## Summary",
            summary or "(No summary generated.)",
            "",
            "## Transcript",
            transcript or f"(Audio saved to {wav_path.name}; transcription unavailable.)",
            "",
        ]
        md_path.write_text("\n".join(body), encoding="utf-8")

        if self.second_brain is not None:
            try:
                self.second_brain.index_folder(str(MEETINGS_DIR))
            except Exception:
                pass

        if summary:
            first_line = " ".join(summary.splitlines()[:2])[:180]
            return f"Meeting notes saved. {first_line}"
        if transcript:
            return f"Meeting transcript saved ({len(transcript.split())} words)."
        return f"Meeting audio saved to {wav_path.name}."
