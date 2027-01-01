from __future__ import annotations

import hashlib
import sqlite3
from pathlib import Path
from typing import List, Tuple

from jarvis.config import DATA_DIR, JarvisConfig
from jarvis.tools.doc_qa import extract_document_text
from jarvis.tools.power_ops import _resolve_path

DB_PATH = DATA_DIR / "second_brain.db"
INDEXED_EXTS = {".txt", ".md", ".py", ".json", ".csv", ".ini", ".cfg", ".log", ".pdf", ".cs", ".cpp", ".h"}
SKIP_DIRS = {
    ".git",
    ".venv",
    "venv",
    "__pycache__",
    "node_modules",
    "Intermediate",
    "Saved",
    "Binaries",
    "DerivedDataCache",
    "Build",
    "obj",
}


class SecondBrain:
    """Fast local SQLite FTS5 personal knowledge index across notes, memories, docs, and project folders."""

    def __init__(self) -> None:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(str(DB_PATH))

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts
                USING fts5(source, title, content)
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS indexed_files (
                    path TEXT PRIMARY KEY,
                    digest TEXT
                )
                """
            )
            conn.commit()

    def sync_notes_and_memories(self, notes: list, memories: list) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM chunks_fts WHERE source LIKE 'nova:%'")
            for n in notes:
                txt = f"{n.get('title', '')} {n.get('text', '')}".strip()
                if txt:
                    conn.execute(
                        "INSERT INTO chunks_fts(source, title, content) VALUES (?, ?, ?)",
                        (f"nova:note:{n.get('id', '')}", "Saved Note", txt),
                    )
            for m in memories:
                txt = str(m.get("fact", "")).strip()
                if txt:
                    conn.execute(
                        "INSERT INTO chunks_fts(source, title, content) VALUES (?, ?, ?)",
                        (f"nova:memory:{m.get('id', '')}", "Personal Memory", txt),
                    )
            conn.commit()

    def index_folder(self, path_or_alias: str, max_files: int = 250) -> str:
        root = _resolve_path(path_or_alias)
        if not root.exists():
            return f"Folder not found: '{path_or_alias}', sir."
        if root.is_file():
            files = [root]
        else:
            files = []
            for p in root.rglob("*"):
                if any(part in SKIP_DIRS for part in p.parts):
                    continue
                if p.is_file() and p.suffix.lower() in INDEXED_EXTS and p.stat().st_size <= 5 * 1024 * 1024:
                    files.append(p)
                    if len(files) >= max_files:
                        break

        indexed = 0
        with self._connect() as conn:
            for fp in files:
                try:
                    raw_text = extract_document_text(fp, max_chars=12000).strip()
                    if not raw_text:
                        continue
                    digest = hashlib.md5(raw_text.encode("utf-8", errors="ignore")).hexdigest()
                    row = conn.execute("SELECT digest FROM indexed_files WHERE path = ?", (str(fp),)).fetchone()
                    if row and row[0] == digest:
                        continue
                    conn.execute("DELETE FROM chunks_fts WHERE source = ?", (str(fp),))
                    # Split into ~900-char chunks for crisp retrieval
                    for idx in range(0, len(raw_text), 900):
                        chunk = raw_text[idx : idx + 1000]
                        conn.execute(
                            "INSERT INTO chunks_fts(source, title, content) VALUES (?, ?, ?)",
                            (str(fp), fp.name, chunk),
                        )
                    conn.execute(
                        "INSERT OR REPLACE INTO indexed_files(path, digest) VALUES (?, ?)",
                        (str(fp), digest),
                    )
                    indexed += 1
                except Exception:
                    continue
            conn.commit()
        return f"Indexed {indexed} file(s) from {root.name} into your Second Brain."

    def search(self, query: str, limit: int = 5) -> List[Tuple[str, str, str]]:
        tokens = [t.strip() for t in "".join(c if c.isalnum() else " " for c in (query or "")).split() if len(t) >= 2]
        if not tokens:
            return []
        fts_query = " OR ".join(f'"{t}"*' for t in tokens[:8])
        try:
            with self._connect() as conn:
                rows = conn.execute(
                    """
                    SELECT source, title, snippet(chunks_fts, 2, '', '', '…', 28)
                    FROM chunks_fts
                    WHERE chunks_fts MATCH ?
                    ORDER BY rank
                    LIMIT ?
                    """,
                    (fts_query, max(1, min(10, int(limit)))),
                ).fetchall()
                return [(str(r[0]), str(r[1]), str(r[2])) for r in rows]
        except Exception:
            return []

    def status(self) -> str:
        with self._connect() as conn:
            files = conn.execute("SELECT COUNT(*) FROM indexed_files").fetchone()[0]
            chunks = conn.execute("SELECT COUNT(*) FROM chunks_fts").fetchone()[0]
        return f"Second Brain holds {files} indexed files and {chunks} searchable chunks."

    def ask(self, query: str, config: JarvisConfig) -> str:
        hits = self.search(query, limit=5)
        if not hits:
            return f"Nothing in your Second Brain matched '{query}', sir."
        context = "\n".join(f"- [{title}] {snip}" for _, title, snip in hits)
        prompt = (
            f"Using ONLY these snippets from the user's personal files, notes, and memories:\n"
            f"{context}\n\n"
            f"Question: {query}\n"
            "Answer in 1-2 short, natural sentences with no markdown."
        )
        from jarvis.core.gemini_client import GeminiClient, resolve_gemini_key
        from jarvis.core.ollama_client import OllamaClient

        if (config.ai_provider or "gemini").lower() == "gemini" and resolve_gemini_key(config.gemini_api_key):
            try:
                gc = GeminiClient(config.gemini_api_key, config.gemini_model)
                resp = gc.generate(
                    contents=[{"role": "user", "parts": [{"text": prompt}]}],
                    temperature=0.2,
                    timeout=20.0,
                )
                parts = (((resp.get("candidates") or [{}])[0].get("content") or {}).get("parts")) or []
                return "".join(str(p.get("text", "")) for p in parts).strip() or "No answer found."
            except Exception as exc:
                return f"Second Brain lookup failed: {exc}"
        try:
            oc = OllamaClient(config.ollama_host)
            resp = oc.chat(
                model=config.ollama_model,
                messages=[{"role": "user", "content": prompt}],
                temperature=0.2,
            )
            return ((resp.get("message") or {}).get("content") or "").strip() or "No answer found."
        except Exception:
            return f"Found in {hits[0][1]}: {hits[0][2]}"
