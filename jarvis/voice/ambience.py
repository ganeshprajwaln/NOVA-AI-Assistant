from __future__ import annotations

import threading
from typing import Optional

import numpy as np

SAMPLE_RATE = 24000


def synthesize_soundscape(kind: str = "arc_hum", seconds: float = 4.0) -> np.ndarray:
    """Generate a seamless loopable offline ambient soundscape using pure NumPy."""
    n = int(SAMPLE_RATE * seconds)
    t = np.linspace(0.0, seconds, n, endpoint=False, dtype=np.float32)
    mode = (kind or "arc_hum").strip().lower().replace(" ", "_")

    if mode in {"brown_noise", "brown", "noise"}:
        rng = np.random.default_rng(42)
        white = rng.standard_normal(n).astype(np.float32)
        brown = np.cumsum(white)
        brown -= np.mean(brown)
        peak = float(np.max(np.abs(brown))) + 1e-6
        sig = (brown / peak) * 0.25
    elif mode in {"rain", "soft_rain"}:
        rng = np.random.default_rng(7)
        white = rng.standard_normal(n).astype(np.float32)
        # Gentle moving-average lowpass for cozy rain texture
        kernel = np.ones(14, dtype=np.float32) / 14.0
        sig = np.convolve(white, kernel, mode="same") * 0.45
    elif mode in {"deep_space", "space", "drone"}:
        sig = (
            0.12 * np.sin(2 * np.pi * 55.0 * t)
            + 0.08 * np.sin(2 * np.pi * 82.4 * t)
            + 0.04 * np.sin(2 * np.pi * 110.0 * t)
        ) * (0.8 + 0.2 * np.sin(2 * np.pi * 0.25 * t))
    else:  # arc_hum (subtle sci-fi reactor pulse)
        sig = (
            0.10 * np.sin(2 * np.pi * 64.0 * t)
            + 0.06 * np.sin(2 * np.pi * 128.0 * t)
            + 0.03 * np.sin(2 * np.pi * 192.0 * t)
        ) * (0.82 + 0.18 * np.sin(2 * np.pi * 0.5 * t))

    # Crossfade edges cleanly to avoid clicks when looping
    fade = min(2048, n // 8)
    env = np.ones(n, dtype=np.float32)
    env[:fade] = np.linspace(0.0, 1.0, fade)
    env[-fade:] = np.linspace(1.0, 0.0, fade)
    return (sig * env).astype(np.float32)


class AmbiencePlayer:
    """Offline looping ambient focus soundscape player (rain, brown noise, arc hum, deep space)."""

    def __init__(self) -> None:
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self.active_kind = ""
        self.volume = 0.45

    @property
    def is_playing(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self, kind: str = "arc_hum", volume: float = 0.45) -> str:
        self.stop()
        clean = (kind or "arc_hum").strip().lower().replace(" ", "_")
        if clean not in {"arc_hum", "rain", "brown_noise", "deep_space", "brown", "space", "drone", "noise", "soft_rain"}:
            clean = "arc_hum"
        self.active_kind = clean
        self.volume = max(0.05, min(1.0, float(volume)))
        self._stop.clear()

        def _loop() -> None:
            try:
                import sounddevice as sd

                wave_buf = synthesize_soundscape(clean, seconds=4.0)
                idx = 0
                block = 2048
                with sd.OutputStream(samplerate=SAMPLE_RATE, channels=1, dtype="float32", blocksize=block) as stream:
                    while not self._stop.is_set():
                        end = idx + block
                        if end <= len(wave_buf):
                            chunk = wave_buf[idx:end]
                        else:
                            chunk = np.concatenate([wave_buf[idx:], wave_buf[: end - len(wave_buf)]])
                        idx = end % len(wave_buf)
                        stream.write((chunk * self.volume).reshape(-1, 1))
            except Exception:
                self.active_kind = ""

        self._thread = threading.Thread(target=_loop, daemon=True)
        self._thread.start()
        return f"Playing {clean.replace('_', ' ')} ambience, sir."

    def stop(self) -> str:
        if not self.is_playing:
            self.active_kind = ""
            return "No ambient soundscape is playing."
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=1.0)
        self._thread = None
        prev = self.active_kind
        self.active_kind = ""
        return f"Stopped {prev.replace('_', ' ')} ambience."
