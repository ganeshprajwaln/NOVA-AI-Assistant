from __future__ import annotations

import base64
import io

import requests
from PIL import Image, ImageGrab

from jarvis.config import JarvisConfig


def inspect_screen(question: str, config: JarvisConfig) -> str:
    from jarvis.core.gemini_client import GeminiClient, resolve_gemini_key
    from jarvis.core.ollama_client import OllamaClient

    prompt = (question or "Briefly describe what is currently visible on my screen.").strip()

    try:
        img = ImageGrab.grab()
        # Keep full-HD sharpness (up to 1920px, JPEG q=92) so small text, UI details, and game items stay crisp
        max_w = 1920
        if img.width > max_w:
            ratio = max_w / float(img.width)
            img = img.resize((max_w, int(img.height * ratio)), Image.Resampling.LANCZOS)
        buf = io.BytesIO()
        img.convert("RGB").save(buf, format="JPEG", quality=92)
        b64 = base64.b64encode(buf.getvalue()).decode("ascii")
    except Exception as exc:
        return f"Couldn't capture the screen: {exc}"

    # Use Gemini frontier vision when configured (fast & razor-sharp!)
    if (config.ai_provider or "gemini").lower() == "gemini" and resolve_gemini_key(config.gemini_api_key):
        try:
            gc = GeminiClient(config.gemini_api_key, config.gemini_model)
            ans = gc.generate_vision_text(
                f"{prompt} Inspect carefully including small text and details. Answer briefly in 1-2 short natural sentences with no markdown.",
                b64,
                timeout=30.0,
            )
            return ans or "I looked at your screen, but got no description."
        except Exception as exc:
            return f"Gemini vision failed: {exc}"

    # Local Ollama vision fallback
    model = (config.vision_model or "qwen2.5vl:3b").strip()
    client = OllamaClient(config.ollama_host)
    try:
        installed = client.list_models(timeout=2.5)
    except Exception as exc:
        return f"Couldn't reach Ollama for screen vision: {exc}"

    if model not in installed:
        return (
            f"Vision model '{model}' is not installed yet. "
            f"Open Settings -> AI Brain to add a Gemini key or pull '{model}'."
        )

    try:
        resp = requests.post(
            f"{config.ollama_host.rstrip('/')}/api/chat",
            json={
                "model": model,
                "messages": [
                    {
                        "role": "user",
                        "content": f"{prompt} Answer concisely in 1-2 short sentences with no markdown.",
                        "images": [b64],
                    }
                ],
                "stream": False,
                "keep_alive": "15m",
                "options": {"temperature": 0.2},
            },
            timeout=90.0,
        )
        resp.raise_for_status()
        text = ((resp.json().get("message") or {}).get("content") or "").strip()
        return text or "I looked at your screen, but couldn't generate a description."
    except Exception as exc:
        return f"Vision analysis failed: {exc}"
