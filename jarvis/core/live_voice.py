from __future__ import annotations

import threading
import time
from typing import Callable, Optional

import numpy as np

SAMPLE_RATE = 16000


class BargeInMonitor:
    """Monitors the microphone while N.O.V.A. speaks so you can interrupt mid-sentence like Jarvis."""

    def __init__(
        self,
        threshold: float = 0.045,
        sustain_seconds: float = 0.24,
        on_barge_in: Optional[Callable[[], None]] = None,
    ) -> None:
        self.threshold = float(threshold)
        self.sustain_seconds = float(sustain_seconds)
        self.on_barge_in = on_barge_in
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=0.6)
        self._thread = None

    def _run(self) -> None:
        try:
            import sounddevice as sd
        except Exception:
            return
        # Short grace period so speaker attack transient doesn't falsely self-interrupt
        if self._stop.wait(0.40):
            return
        block = 1024
        needed = max(2, int(SAMPLE_RATE * self.sustain_seconds / block))
        hits = 0
        try:
            with sd.InputStream(samplerate=SAMPLE_RATE, channels=1, dtype="float32", blocksize=block) as stream:
                while not self._stop.is_set():
                    data, _ = stream.read(block)
                    rms = float(np.sqrt(np.mean(np.square(data[:, 0]))))
                    if rms >= self.threshold:
                        hits += 1
                        if hits >= needed:
                            if self.on_barge_in:
                                self.on_barge_in()
                            return
                    else:
                        hits = max(0, hits - 1)
        except Exception:
            return
