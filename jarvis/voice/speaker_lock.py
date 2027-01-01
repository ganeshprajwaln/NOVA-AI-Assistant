from __future__ import annotations

import json
import threading
import time
from typing import Optional, Tuple

import numpy as np

from jarvis.config import DATA_DIR

VOICEPRINT_PATH = DATA_DIR / "voiceprint.json"
SAMPLE_RATE = 16000


def _mel_filterbank(n_fft: int, sr: int = SAMPLE_RATE, n_mels: int = 24) -> np.ndarray:
    """Create a lightweight triangular Mel filterbank matrix using pure NumPy."""
    def hz_to_mel(hz: np.ndarray) -> np.ndarray:
        return 2595.0 * np.log10(1.0 + hz / 700.0)

    def mel_to_hz(mel: np.ndarray) -> np.ndarray:
        return 700.0 * (10.0 ** (mel / 2595.0) - 1.0)

    low_mel = hz_to_mel(np.array(80.0))
    high_mel = hz_to_mel(np.array(min(sr / 2.0, 7600.0)))
    mel_points = np.linspace(low_mel, high_mel, n_mels + 2)
    hz_points = mel_to_hz(mel_points)
    bins = np.floor((n_fft + 1) * hz_points / sr).astype(int)
    fbank = np.zeros((n_mels, n_fft // 2 + 1), dtype=np.float32)
    for m in range(1, n_mels + 1):
        f_m_minus, f_m, f_m_plus = bins[m - 1], bins[m], bins[m + 1]
        if f_m <= f_m_minus:
            f_m = f_m_minus + 1
        if f_m_plus <= f_m:
            f_m_plus = f_m + 1
        for k in range(f_m_minus, min(f_m, fbank.shape[1])):
            fbank[m - 1, k] = (k - f_m_minus) / (f_m - f_m_minus)
        for k in range(f_m, min(f_m_plus, fbank.shape[1])):
            fbank[m - 1, k] = (f_m_plus - k) / (f_m_plus - f_m)
    return fbank


_FBANK_CACHE = _mel_filterbank(512, SAMPLE_RATE, 24)


def extract_voice_embedding(audio: np.ndarray, sr: int = SAMPLE_RATE) -> Optional[np.ndarray]:
    """Extract a compact L2-normalized spectral voiceprint embedding from 16kHz mono audio."""
    if audio is None or len(audio) < int(sr * 0.35):
        return None
    sig = np.asarray(audio, dtype=np.float32).flatten()
    if np.max(np.abs(sig)) > 1.5:
        sig = sig / 32768.0

    # Pre-emphasis
    sig = np.append(sig[0], sig[1:] - 0.97 * sig[:-1])
    frame_len = 512
    hop = 160
    if len(sig) < frame_len:
        return None

    # Frame & energy VAD to keep only voiced speech frames
    n_frames = 1 + (len(sig) - frame_len) // hop
    idx = np.arange(frame_len)[None, :] + (np.arange(n_frames) * hop)[:, None]
    frames = sig[idx]
    energies = np.sqrt(np.mean(frames * frames, axis=1) + 1e-12)
    thresh = max(0.008, float(np.percentile(energies, 40)))
    voiced = frames[energies >= thresh]
    if len(voiced) < 4:
        return None

    window = np.hanning(frame_len).astype(np.float32)
    spec = np.abs(np.fft.rfft(voiced * window[None, :], n=frame_len, axis=1)) ** 2
    mel = np.log(np.maximum(spec @ _FBANK_CACHE.T, 1e-10))
    # Cepstral mean normalization reduces mic/volume differences
    mel_norm = mel - np.mean(mel, axis=1, keepdims=True)
    feat_mean = np.mean(mel_norm, axis=0)
    feat_std = np.std(mel_norm, axis=0)

    # Spectral shape stats (centroid + bandwidth proxy)
    freqs = np.linspace(0.0, sr / 2.0, spec.shape[1], dtype=np.float32)
    mag = np.sqrt(spec + 1e-12)
    mag_sum = np.sum(mag, axis=1, keepdims=True) + 1e-9
    centroid = np.sum(mag * freqs[None, :], axis=1) / mag_sum[:, 0] / (sr / 2.0)
    zcr = np.mean(np.abs(np.diff(np.sign(voiced), axis=1)), axis=1) / 2.0

    vec = np.concatenate(
        [
            feat_mean,
            feat_std * 0.5,
            np.array([float(np.mean(centroid)), float(np.std(centroid)), float(np.mean(zcr))], dtype=np.float32),
        ]
    ).astype(np.float32)
    norm = float(np.linalg.norm(vec))
    if norm < 1e-8:
        return None
    return vec / norm


def cosine_similarity(a: np.ndarray, b: np.ndarray) -> float:
    na = float(np.linalg.norm(a))
    nb = float(np.linalg.norm(b))
    if na < 1e-8 or nb < 1e-8:
        return 0.0
    return float(np.dot(a, b) / (na * nb))


class SpeakerLock:
    """Offline personal voiceprint verifier to prevent strangers/videos from waking N.O.V.A."""

    def __init__(self, threshold: float = 0.72) -> None:
        self.threshold = max(0.45, min(0.95, float(threshold)))
        self._lock = threading.Lock()
        self._embedding: Optional[np.ndarray] = self._load()

    def _load(self) -> Optional[np.ndarray]:
        try:
            if VOICEPRINT_PATH.exists():
                data = json.loads(VOICEPRINT_PATH.read_text(encoding="utf-8"))
                vec = data.get("embedding")
                if isinstance(vec, list) and len(vec) >= 20:
                    arr = np.asarray(vec, dtype=np.float32)
                    norm = float(np.linalg.norm(arr))
                    if norm > 1e-8:
                        return arr / norm
        except Exception:
            pass
        return None

    def is_enrolled(self) -> bool:
        with self._lock:
            return self._embedding is not None

    def set_threshold(self, threshold: float) -> None:
        self.threshold = max(0.45, min(0.95, float(threshold)))

    def save_embedding(self, embedding: np.ndarray) -> None:
        norm = float(np.linalg.norm(embedding))
        if norm < 1e-8:
            raise ValueError("Invalid voice embedding")
        emb = embedding / norm
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        VOICEPRINT_PATH.write_text(
            json.dumps(
                {
                    "embedding": [round(float(x), 6) for x in emb.tolist()],
                    "sample_rate": SAMPLE_RATE,
                    "created_at": time.strftime("%Y-%m-%d %H:%M:%S"),
                },
                indent=2,
            ),
            encoding="utf-8",
        )
        with self._lock:
            self._embedding = emb

    def clear(self) -> str:
        with self._lock:
            self._embedding = None
        try:
            if VOICEPRINT_PATH.exists():
                VOICEPRINT_PATH.unlink()
        except Exception:
            pass
        return "Voiceprint cleared. Voice lock is now disabled until you re-enroll."

    def verify_audio(self, audio: np.ndarray, sr: int = SAMPLE_RATE) -> Tuple[bool, float]:
        """Verify audio matches enrolled speaker. Returns (allowed, similarity_score)."""
        with self._lock:
            ref = self._embedding
        if ref is None:
            return (True, 1.0)
        emb = extract_voice_embedding(audio, sr=sr)
        if emb is None:
            return (False, 0.0)
        score = cosine_similarity(ref, emb)
        return (score >= self.threshold, score)

    def enroll_from_mic(self, duration: float = 4.0) -> str:
        """Record a short voice sample from the default mic and store the personal voiceprint."""
        try:
            import sounddevice as sd

            secs = max(2.5, min(8.0, float(duration)))
            audio = sd.rec(int(secs * SAMPLE_RATE), samplerate=SAMPLE_RATE, channels=1, dtype="float32")
            sd.wait()
            samples = audio[:, 0]
            rms = float(np.sqrt(np.mean(samples * samples)))
            if rms < 0.008:
                return "I barely heard you. Please speak normally closer to the mic and try again."
            emb = extract_voice_embedding(samples, sr=SAMPLE_RATE)
            if emb is None:
                return "Couldn't capture enough clear speech. Try speaking a full sentence."
            self.save_embedding(emb)
            return "Voiceprint enrolled, sir. N.O.V.A. now recognizes your voice."
        except Exception as exc:
            return f"Voice enrollment failed: {exc}"

    def status(self, enabled: bool = False) -> str:
        if not self.is_enrolled():
            return "Voice lock has no voiceprint yet. Say 'enroll my voice' to set it up."
        state = "active" if enabled else "enrolled (currently turned off)"
        return f"Voice lock is {state} at threshold {self.threshold:.2f}."
