from __future__ import annotations

import os
from pathlib import Path
from typing import List

import psutil

from jarvis.config import DATA_DIR, JarvisConfig
from jarvis.core.gemini_client import resolve_gemini_key
from jarvis.core.ollama_client import OllamaClient
from jarvis.tools.system_ctrl import get_gpu_stats
from jarvis.voice.wake_word import VOSK_MODEL_DIR


def run_diagnostics(config: JarvisConfig) -> str:
    """Fast 3-second health check across mic, TTS, wake word, AI brains, GPU, and disk."""
    checks: List[str] = []

    # Mic check
    try:
        import sounddevice as sd

        mic = sd.query_devices(kind="input")
        checks.append(f"OK Mic: {mic['name'][:28]}")
    except Exception:
        checks.append("FAIL Mic unavailable")

    # Wake word model
    if VOSK_MODEL_DIR.exists():
        checks.append("OK Wake model ready")
    else:
        checks.append("WARN Wake model not downloaded yet")

    # Piper neural voice
    piper_dir = DATA_DIR / "models" / "piper"
    if piper_dir.exists() and any(piper_dir.glob("*.onnx")):
        checks.append("OK Piper TTS voice cached")
    else:
        checks.append("WARN Piper voice will download on first speak")

    # AI brains
    if resolve_gemini_key(config.gemini_api_key):
        checks.append(f"OK Gemini key set ({config.gemini_model})")
    else:
        checks.append("WARN No Gemini key configured")

    try:
        if OllamaClient(config.ollama_host).is_running():
            checks.append("OK Ollama online")
        else:
            checks.append("INFO Ollama offline")
    except Exception:
        checks.append("INFO Ollama offline")

    # GPU
    gpu = get_gpu_stats()
    if gpu:
        checks.append(f"OK GPU: {gpu['name']} ({gpu['gpu_temp']}C, {gpu['gpu_percent']}%)")
    else:
        checks.append("INFO No NVIDIA GPU telemetry")

    # Disk
    free_gb = psutil.disk_usage(os.environ.get("SystemDrive", "C:\\") + "\\").free / (1024**3)
    checks.append(f"{'OK' if free_gb > 15 else 'WARN'} Disk free: {free_gb:.0f} GB")

    return "Diagnostics — " + " | ".join(checks) + "."
