from __future__ import annotations

from pathlib import Path
from typing import Optional

from jarvis.config import JarvisConfig
from jarvis.tools.files_web import _search_user_files
from jarvis.tools.power_ops import _resolve_path


def _find_doc(path_or_query: str) -> Optional[Path]:
    candidate = _resolve_path(path_or_query)
    if candidate.exists() and candidate.is_file():
        return candidate
    found = _search_user_files(path_or_query)
    if found and found.is_file():
        return found
    return None


def extract_document_text(path: Path, max_chars: int = 18000) -> str:
    ext = path.suffix.lower()
    if ext == ".pdf":
        from pypdf import PdfReader

        reader = PdfReader(str(path))
        chunks = []
        total = 0
        for page in reader.pages:
            txt = (page.extract_text() or "").strip()
            if txt:
                chunks.append(txt)
                total += len(txt)
                if total >= max_chars:
                    break
        return "\n\n".join(chunks)[:max_chars]
    return path.read_text(encoding="utf-8", errors="ignore")[:max_chars]


def ask_document(path_or_query: str, question: str, config: JarvisConfig) -> str:
    from jarvis.core.gemini_client import GeminiClient, resolve_gemini_key
    from jarvis.core.ollama_client import OllamaClient

    doc = _find_doc(path_or_query)
    if doc is None:
        return f"Couldn't find a document matching '{path_or_query}', sir."

    try:
        text = extract_document_text(doc)
    except Exception as exc:
        return f"Couldn't read '{doc.name}': {exc}"

    if not text.strip():
        return f"'{doc.name}' appears to have no readable text."

    prompt = (
        f"Document: {doc.name}\n"
        f"Content:\n{text}\n\n"
        f"Question: {question or 'Summarize this document briefly.'}\n"
        "Answer in 1-3 short, spoken-friendly sentences with no markdown."
    )

    if (config.ai_provider or "gemini").lower() == "gemini" and resolve_gemini_key(config.gemini_api_key):
        try:
            gc = GeminiClient(config.gemini_api_key, config.gemini_model)
            resp = gc.generate(
                contents=[{"role": "user", "parts": [{"text": prompt}]}],
                temperature=0.2,
                timeout=30.0,
            )
            parts = (((resp.get("candidates") or [{}])[0].get("content") or {}).get("parts")) or []
            return "".join(str(p.get("text", "")) for p in parts).strip() or "No answer generated."
        except Exception as exc:
            return f"Document Q&A failed: {exc}"

    try:
        oc = OllamaClient(config.ollama_host)
        resp = oc.chat(
            model=config.ollama_model,
            messages=[{"role": "user", "content": prompt}],
            temperature=0.2,
        )
        return ((resp.get("message") or {}).get("content") or "").strip() or "No answer generated."
    except Exception as exc:
        return f"Local document Q&A failed: {exc}"
