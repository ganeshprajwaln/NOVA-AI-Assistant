from __future__ import annotations

import base64
import io
import re
import threading
import time
from typing import Optional, Tuple

import requests
from PIL import Image, ImageGrab

from jarvis.config import JarvisConfig

_DETAIL_RE = re.compile(
    r"\b(read|text|error|code|small|tiny|skin|weapon|gun|item|number|label|price|score|stats|detail|translate|spelling)\b",
    re.IGNORECASE,
)

# Persistent warm client so Gemini reuses the TLS socket (saves ~400-800ms per call!)
_CLIENT_LOCK = threading.Lock()
_CACHED_GEMINI = None
_CACHED_KEY_MODEL = ("", "")

# Tiny 2.5s frame cache to avoid re-capturing on instant follow-up questions
_FRAME_LOCK = threading.Lock()
_FRAME_CACHE: Tuple[float, int, int, str] = (0.0, 0, 0, "")


def _get_active_window_title() -> str:
    try:
        import win32gui

        hwnd = win32gui.GetForegroundWindow()
        return (win32gui.GetWindowText(hwnd) or "").strip()[:120] if hwnd else ""
    except Exception:
        return ""


def _fast_grab_rgb() -> Image.Image:
    """Fast Win32 BitBlt screen capture (~3-5x faster than ImageGrab), with PIL fallback."""
    try:
        import win32con
        import win32gui
        import win32ui

        hwnd = win32gui.GetDesktopWindow()
        u32 = __import__("ctypes").windll.user32
        w = int(u32.GetSystemMetrics(0))
        h = int(u32.GetSystemMetrics(1))
        if w <= 0 or h <= 0:
            raise RuntimeError("Invalid screen metrics")
        hwnd_dc = win32gui.GetWindowDC(hwnd)
        mfc_dc = win32ui.CreateDCFromHandle(hwnd_dc)
        save_dc = mfc_dc.CreateCompatibleDC()
        bmp = win32ui.CreateBitmap()
        bmp.CreateCompatibleBitmap(mfc_dc, w, h)
        save_dc.SelectObject(bmp)
        save_dc.BitBlt((0, 0), (w, h), mfc_dc, (0, 0), win32con.SRCCOPY)
        raw = bmp.GetBitmapBits(True)
        img = Image.frombuffer("RGB", (w, h), raw, "raw", "BGRX", 0, 1)
        win32gui.DeleteObject(bmp.GetHandle())
        save_dc.DeleteDC()
        mfc_dc.DeleteDC()
        win32gui.ReleaseDC(hwnd, hwnd_dc)
        return img
    except Exception:
        return ImageGrab.grab().convert("RGB")


def capture_screen_jpeg_b64(max_w: int = 1024, quality: int = 76, use_cache: bool = True) -> str:
    """Capture screen and encode to a compact base64 JPEG (adaptive size, optional 2.5s cache)."""
    global _FRAME_CACHE
    now = time.monotonic()
    if use_cache:
        with _FRAME_LOCK:
            ts, cw, cq, cached = _FRAME_CACHE
            if cached and (now - ts) <= 2.5 and cw == max_w and cq == quality:
                return cached

    img = _fast_grab_rgb()
    if img.width > max_w:
        ratio = max_w / float(img.width)
        # BILINEAR is ~3x faster than LANCZOS with virtually identical UI/text clarity at 1024-1440px
        img = img.resize((max_w, int(img.height * ratio)), Image.Resampling.BILINEAR)
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=quality, optimize=False)
    b64 = base64.b64encode(buf.getvalue()).decode("ascii")

    with _FRAME_LOCK:
        _FRAME_CACHE = (now, max_w, quality, b64)
    return b64


def _get_warm_gemini(api_key: str, model: str):
    global _CACHED_GEMINI, _CACHED_KEY_MODEL
    from jarvis.core.gemini_client import GeminiClient

    km = ((api_key or "").strip(), (model or "gemini-3.5-flash-lite").strip())
    with _CLIENT_LOCK:
        if _CACHED_GEMINI is None or _CACHED_KEY_MODEL != km:
            _CACHED_GEMINI = GeminiClient(km[0], km[1])
            _CACHED_KEY_MODEL = km
        return _CACHED_GEMINI


def inspect_image_bytes(jpeg_bytes: bytes, question: str, config: JarvisConfig) -> str:
    """Analyze a cropped image region (e.g. Snip-and-Ask) at full native sharpness via warm Gemini / Ollama."""
    from jarvis.core.gemini_client import resolve_gemini_key

    b64 = base64.b64encode(jpeg_bytes).decode("ascii")
    prompt = (question or "Explain clearly what is in this screenshot region.").strip()
    full_prompt = f"{prompt} Inspect carefully including small text and details. Answer briefly in 1-2 short spoken sentences with no markdown."

    key = resolve_gemini_key(config.gemini_api_key)
    if (config.ai_provider or "gemini").lower() == "gemini" and key:
        try:
            gc = _get_warm_gemini(key, config.gemini_model)
            ans = gc.generate_vision_text(full_prompt, b64, temperature=0.1, timeout=15.0)
            if ans:
                return ans
        except Exception as exc:
            last_err = str(exc)
        else:
            last_err = ""
    else:
        last_err = ""

    model = (config.vision_model or "qwen2.5vl:3b").strip()
    try:
        resp = requests.post(
            f"{config.ollama_host.rstrip('/')}/api/chat",
            json={
                "model": model,
                "messages": [{"role": "user", "content": full_prompt, "images": [b64]}],
                "stream": False,
                "keep_alive": "30m",
                "options": {"temperature": 0.15, "num_predict": 100},
            },
            timeout=45.0,
        )
        resp.raise_for_status()
        text = ((resp.json().get("message") or {}).get("content") or "").strip()
        return text or "Couldn't describe that region."
    except Exception as exc:
        return f"Region analysis failed: {last_err or exc}"


def inspect_screen(question: str, config: JarvisConfig) -> str:
    """Fast adaptive screen recognition: BitBlt capture + warm TLS Gemini + compact JPEG + Ollama fallback."""
    from jarvis.core.gemini_client import resolve_gemini_key

    prompt = (question or "Briefly describe what is currently visible on my screen.").strip()
    win_title = _get_active_window_title()
    needs_detail = bool(_DETAIL_RE.search(prompt))
    # Adaptive payload: ~70 KB for instant answers, sharper ~150 KB when reading small text/errors/items
    max_w = 1440 if needs_detail else 1024
    quality = 82 if needs_detail else 76

    try:
        b64 = capture_screen_jpeg_b64(max_w=max_w, quality=quality, use_cache=True)
    except Exception as exc:
        return f"Couldn't capture the screen: {exc}"

    title_hint = f" Active window title: '{win_title}'." if win_title else ""
    full_prompt = f"{prompt}{title_hint} Answer immediately in 1-2 short spoken sentences with no markdown."

    # 1. Fast warm Gemini Vision path
    key = resolve_gemini_key(config.gemini_api_key)
    if (config.ai_provider or "gemini").lower() == "gemini" and key:
        try:
            gc = _get_warm_gemini(key, config.gemini_model)
            ans = gc.generate_vision_text(
                full_prompt,
                b64,
                temperature=0.1,
                timeout=15.0,
            )
            if ans:
                return ans
        except Exception as exc:
            # Fall through cleanly to local Ollama if available, otherwise report concise error
            last_err = str(exc)
        else:
            last_err = ""
    else:
        last_err = ""

    # 2. Fast local Ollama vision fallback (skip wasteful list_models round-trip!)
    model = (config.vision_model or "qwen2.5vl:3b").strip()
    try:
        local_b64 = b64 if max_w <= 896 else capture_screen_jpeg_b64(max_w=896, quality=72, use_cache=False)
        resp = requests.post(
            f"{config.ollama_host.rstrip('/')}/api/chat",
            json={
                "model": model,
                "messages": [
                    {
                        "role": "user",
                        "content": full_prompt,
                        "images": [local_b64],
                    }
                ],
                "stream": False,
                "keep_alive": "30m",
                "options": {"temperature": 0.15, "num_predict": 80},
            },
            timeout=45.0,
        )
        if resp.status_code == 404:
            if last_err:
                return f"Screen vision failed: {last_err}"
            return (
                f"Vision model '{model}' is not installed yet. "
                f"Open Settings -> AI Brain to add a Gemini key or pull '{model}'."
            )
        resp.raise_for_status()
        text = ((resp.json().get("message") or {}).get("content") or "").strip()
        return text or "I looked at your screen, but couldn't generate a description."
    except Exception as exc:
        if last_err:
            return f"Screen vision failed: {last_err}"
        return f"Vision analysis failed: {exc}"
