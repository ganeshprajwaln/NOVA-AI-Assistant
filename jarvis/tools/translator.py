from __future__ import annotations

from typing import Callable, Optional

from jarvis.tools.clipboard import write_clipboard


def translate_text(
    text: str,
    target_language: str = "Spanish",
    llm_ask: Optional[Callable[[str], str]] = None,
    copy_to_clipboard: bool = True,
) -> str:
    body = (text or "").strip()
    lang = (target_language or "Spanish").strip()
    if not body:
        return "Tell me what you'd like translated."
    if llm_ask is None:
        return "No AI model is available to translate right now."
    try:
        out = (
            llm_ask(
                f"Translate the following into natural {lang}. Return ONLY the translated text with zero quotes or commentary:\n\n{body}"
            )
            or ""
        ).strip()
        if not out:
            return "Couldn't generate a translation."
        if copy_to_clipboard:
            write_clipboard(out)
        return out
    except Exception as exc:
        return f"Translation failed: {exc}"
