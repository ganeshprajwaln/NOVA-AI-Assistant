from __future__ import annotations

import queue
import threading
import time
from typing import Callable, Dict, List, Optional

import numpy as np

from jarvis.config import DATA_DIR, JarvisConfig

SVS_FLAGS_ASYNC = 1
SVS_PURGE_BEFORE_SPEAK = 2

PIPER_MODEL_DIR = DATA_DIR / "models" / "piper"

_PIPER_LABELS = {
    "en_GB-alan-medium": "British Male — Alan (J.A.R.V.I.S. style)",
    "en_US-lessac-medium": "American — Lessac (Clean neutral)",
}


def list_piper_voices() -> List[Dict[str, str]]:
    found: List[Dict[str, str]] = []
    if PIPER_MODEL_DIR.exists():
        for onnx in sorted(PIPER_MODEL_DIR.glob("*.onnx")):
            stem = onnx.stem
            found.append({"id": stem, "name": _PIPER_LABELS.get(stem, stem)})
    return found


def list_system_voices() -> List[Dict[str, str]]:
    try:
        import pythoncom
        import win32com.client

        pythoncom.CoInitialize()
        speaker = win32com.client.Dispatch("SAPI.SpVoice")
        voices = []
        raw_voices = speaker.GetVoices()
        for i in range(raw_voices.Count):
            v = raw_voices.Item(i)
            voices.append({"id": str(v.Id), "name": str(v.GetDescription())})
        return voices
    except Exception:
        return []


def _wpm_to_sapi_rate(wpm: int) -> int:
    return max(-10, min(10, int(round((int(wpm) - 180) / 15.0))))


class TextToSpeech:
    """Offline neural TTS (Piper — British male Jarvis voice) with Windows SAPI5 fallback."""

    def __init__(
        self,
        config: JarvisConfig,
        on_start: Optional[Callable[[], None]] = None,
        on_done: Optional[Callable[[], None]] = None,
    ) -> None:
        self.config = config
        self.on_start = on_start
        self.on_done = on_done
        self._queue: "queue.Queue[object]" = queue.Queue()
        self._stop_event = threading.Event()
        self._speaking = threading.Event()
        self._piper_voice = None
        self._piper_loaded_name = ""
        self._piper_failed_name = ""
        self._thread = threading.Thread(target=self._worker, daemon=True)
        self._thread.start()

    @property
    def is_speaking(self) -> bool:
        return self._speaking.is_set()

    def update_config(self, config: JarvisConfig) -> None:
        self.config = config

    def speak(self, text: str) -> None:
        clean = (text or "").strip()
        if not clean or not self.config.tts_enabled:
            return
        self._queue.put(clean)

    def speak_and_wait(
        self,
        text: str,
        cancel_event: Optional[threading.Event] = None,
        timeout: float = 15.0,
    ) -> None:
        clean = (text or "").strip()
        if not clean or not self.config.tts_enabled:
            return
        done_evt = threading.Event()
        self._queue.put((clean, done_evt))
        deadline = time.monotonic() + timeout
        while not done_evt.is_set() and time.monotonic() < deadline:
            if cancel_event and cancel_event.is_set():
                self.stop()
                return
            time.sleep(0.05)

    def stop(self) -> None:
        self._stop_event.set()
        while not self._queue.empty():
            try:
                self._queue.get_nowait()
            except queue.Empty:
                break
        try:
            import sounddevice as sd

            sd.stop()
        except Exception:
            pass

    def shutdown(self) -> None:
        self.stop()
        self._queue.put(None)

    def _target_piper_name(self) -> str:
        desired = (self.config.piper_voice or "en_GB-alan-medium").strip()
        if (PIPER_MODEL_DIR / f"{desired}.onnx").exists():
            return desired
        for fallback in ("en_GB-alan-medium", "en_US-lessac-medium"):
            if (PIPER_MODEL_DIR / f"{fallback}.onnx").exists():
                return fallback
        return desired

    def _ensure_piper(self):
        target = self._target_piper_name()
        if self._piper_voice is not None and self._piper_loaded_name == target:
            return self._piper_voice
        if self._piper_failed_name == target:
            return None
        model_path = PIPER_MODEL_DIR / f"{target}.onnx"
        if not model_path.exists():
            return None
        try:
            try:
                from piper_tts import PiperVoice
            except ImportError:
                from piper import PiperVoice

            self._piper_voice = PiperVoice.load(str(model_path))
            self._piper_loaded_name = target
            self._piper_failed_name = ""
            return self._piper_voice
        except Exception:
            self._piper_failed_name = target
            return None

    def _build_syn_config(self):
        try:
            from piper_tts import SynthesisConfig

            # Slight briskness & calmer prosody for poised British butler-AI cadence
            rate_scale = max(0.75, min(1.25, 180.0 / max(120.0, float(self.config.tts_rate))))
            length_scale = round(rate_scale * 0.96, 3)
            return SynthesisConfig(
                length_scale=length_scale,
                noise_scale=0.52,
                noise_w_scale=0.65,
            )
        except Exception:
            return None

    def _speak_piper(self, text: str) -> bool:
        voice = self._ensure_piper()
        if voice is None:
            return False
        try:
            import sounddevice as sd

            syn_cfg = self._build_syn_config()
            arrays: List[np.ndarray] = []
            sample_rate = int(voice.config.sample_rate)
            gen = voice.synthesize(text, syn_config=syn_cfg) if syn_cfg is not None else voice.synthesize(text)
            for chunk in gen:
                if self._stop_event.is_set():
                    return True
                arr = np.asarray(chunk.audio_float_array, dtype=np.float32)
                if arr.size > 0:
                    arrays.append(arr)
                    sample_rate = int(getattr(chunk, "sample_rate", sample_rate))
            if not arrays or self._stop_event.is_set():
                return True

            audio = np.concatenate(arrays, axis=0)
            # Gentle smoothing / broadcast presence + clean volume scaling
            vol = max(0.0, min(1.0, float(self.config.tts_volume)))
            audio = np.clip(audio * vol * 1.05, -1.0, 1.0)

            sd.play(audio, samplerate=sample_rate)
            duration_s = audio.size / float(sample_rate)
            deadline = time.monotonic() + duration_s + 0.35
            while time.monotonic() < deadline:
                if self._stop_event.is_set():
                    sd.stop()
                    return True
                time.sleep(0.04)
            sd.stop()
            return True
        except Exception:
            return False

    def _select_sapi_voice(self, speaker, voice_id: str) -> None:
        if not voice_id:
            return
        try:
            raw_voices = speaker.GetVoices()
            for i in range(raw_voices.Count):
                v = raw_voices.Item(i)
                if str(v.Id) == voice_id:
                    speaker.Voice = v
                    return
        except Exception:
            pass

    def _worker(self) -> None:
        import pythoncom
        import win32com.client

        pythoncom.CoInitialize()
        speaker = None
        try:
            speaker = win32com.client.Dispatch("SAPI.SpVoice")
        except Exception:
            speaker = None

        while True:
            item = self._queue.get()
            if item is None:
                break
            done_evt: Optional[threading.Event] = None
            if isinstance(item, tuple):
                text, done_evt = item
            else:
                text = str(item)
            if not self.config.tts_enabled:
                if done_evt:
                    done_evt.set()
                continue

            self._stop_event.clear()
            self._speaking.set()
            if self.on_start:
                self.on_start()

            try:
                spoke = False
                if (self.config.tts_engine or "piper").lower() == "piper":
                    spoke = self._speak_piper(text)

                if not spoke and not self._stop_event.is_set():
                    if speaker is None:
                        speaker = win32com.client.Dispatch("SAPI.SpVoice")
                    speaker.Rate = _wpm_to_sapi_rate(self.config.tts_rate)
                    speaker.Volume = max(0, min(100, int(round(float(self.config.tts_volume) * 100))))
                    self._select_sapi_voice(speaker, self.config.tts_voice_id)
                    speaker.Speak(text, SVS_FLAGS_ASYNC | SVS_PURGE_BEFORE_SPEAK)
                    while not self._stop_event.is_set():
                        if speaker.WaitUntilDone(80):
                            break
                    if self._stop_event.is_set():
                        speaker.Speak("", SVS_FLAGS_ASYNC | SVS_PURGE_BEFORE_SPEAK)
                        time.sleep(0.05)
            except Exception:
                pass
            finally:
                self._speaking.clear()
                if done_evt:
                    done_evt.set()
                if self.on_done:
                    self.on_done()
