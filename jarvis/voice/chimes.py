from __future__ import annotations

import threading

import numpy as np


def _play_wave(samples: np.ndarray, sample_rate: int = 44100) -> None:
    def _run() -> None:
        try:
            import sounddevice as sd

            sd.play(samples.astype(np.float32), samplerate=sample_rate, blocking=False)
        except Exception:
            pass

    threading.Thread(target=_run, daemon=True).start()


def _tone(freq: float, dur: float, sr: int = 44100, amp: float = 0.08) -> np.ndarray:
    t = np.linspace(0, dur, int(sr * dur), endpoint=False)
    # Soft fade-in / exponential decay for silky glass sci-fi feel
    env = np.minimum(1.0, t / 0.008) * np.exp(-t * 9.0)
    wave = np.sin(2.0 * np.pi * freq * t) + 0.25 * np.sin(4.0 * np.pi * freq * t)
    return wave * env * amp


def play_wake_chime() -> None:
    """Soft futuristic rising dual-tone chirp (replaces harsh Windows Beep)."""
    sr = 44100
    a = _tone(587.33, 0.14, sr, 0.075)  # D5
    b = _tone(880.00, 0.22, sr, 0.085)  # A5
    pad = np.zeros(int(sr * 0.04))
    _play_wave(np.concatenate([a, pad, b]), sr)


def play_alert_chime() -> None:
    """Crisp three-note holographic chime for timers & reminders."""
    sr = 44100
    a = _tone(659.25, 0.15, sr, 0.08)  # E5
    b = _tone(880.00, 0.15, sr, 0.08)  # A5
    c = _tone(1174.66, 0.30, sr, 0.09)  # D6
    gap = np.zeros(int(sr * 0.03))
    _play_wave(np.concatenate([a, gap, b, gap, c]), sr)
