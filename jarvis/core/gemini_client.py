from __future__ import annotations

import os
import re
import time
from typing import Any, Dict, List, Optional

import requests

GEMINI_API_BASE = "https://generativelanguage.googleapis.com/v1beta/models"


class GeminiError(RuntimeError):
    """Raised when calling the Gemini REST API fails."""


def _convert_schema(schema: Dict[str, Any]) -> Dict[str, Any]:
    if not isinstance(schema, dict):
        return {"type": "STRING"}

    out: Dict[str, Any] = {}
    t = schema.get("type")
    if isinstance(t, str):
        out["type"] = t.upper()
    if "description" in schema and schema["description"]:
        out["description"] = str(schema["description"])
    if "enum" in schema and isinstance(schema["enum"], list):
        out["enum"] = [str(v) for v in schema["enum"]]
    if "properties" in schema and isinstance(schema["properties"], dict):
        out["properties"] = {k: _convert_schema(v) for k, v in schema["properties"].items()}
    if "required" in schema and isinstance(schema["required"], list):
        valid_props = set(out.get("properties", {}).keys())
        req = [r for r in schema["required"] if not valid_props or r in valid_props]
        if req:
            out["required"] = req
    if "items" in schema and isinstance(schema["items"], dict):
        out["items"] = _convert_schema(schema["items"])
    if "type" not in out:
        out["type"] = "OBJECT" if "properties" in out else "STRING"
    return out


def ollama_tools_to_gemini(ollama_schemas: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    declarations: List[Dict[str, Any]] = []
    for item in ollama_schemas:
        fn = item.get("function") or {}
        name = str(fn.get("name", "")).strip()
        if not name:
            continue
        desc = str(fn.get("description", "")).strip()
        params = fn.get("parameters") or {"type": "object", "properties": {}}
        decl: Dict[str, Any] = {"name": name, "description": desc}
        props = params.get("properties") or {}
        if props:
            decl["parameters"] = _convert_schema(params)
        declarations.append(decl)
    return [{"functionDeclarations": declarations}] if declarations else []


def resolve_gemini_key(config_key: str) -> str:
    k = (config_key or "").strip()
    if k:
        return k
    return os.environ.get("GEMINI_API_KEY", "").strip()


class GeminiClient:
    """Fast pooled REST client for Google Gemini with keep-alive, retries, and auto-fallback."""

    def __init__(self, api_key: str = "", model: str = "gemini-3.5-flash-lite") -> None:
        self.api_key = api_key.strip()
        self.model = (model or "gemini-3.5-flash-lite").strip()
        # Persistent HTTP session reuses warm TLS socket (saves ~400-800ms per command!)
        self._session = requests.Session()
        self._session.headers.update({"Content-Type": "application/json"})

    def configure(self, api_key: str, model: str) -> None:
        self.api_key = (api_key or "").strip()
        self.model = (model or "gemini-3.5-flash-lite").strip()

    def has_key(self) -> bool:
        return bool(resolve_gemini_key(self.api_key))

    def list_models(self) -> List[str]:
        key = resolve_gemini_key(self.api_key)
        if not key:
            return []
        url = f"{GEMINI_API_BASE}?key={key}"
        r = self._session.get(url, timeout=12.0)
        if r.status_code >= 400:
            try:
                msg = r.json().get("error", {}).get("message", r.text)
            except Exception:
                msg = r.text
            raise GeminiError(f"Gemini API error ({r.status_code}): {str(msg)[:180]}")
        models: List[str] = []
        for m in r.json().get("models", []):
            methods = m.get("supportedGenerationMethods") or []
            name = str(m.get("name", "")).removeprefix("models/").strip()
            if "generateContent" in methods and name and "gemini" in name.lower():
                low = name.lower()
                if any(bad in low for bad in ("embedding", "imagen", "tts", "audio", "robotics", "computer-use")):
                    continue
                models.append(name)
        return models

    def pick_best_flash_model(self, available: List[str], exclude: Optional[set] = None) -> Optional[str]:
        skip = exclude or set()
        candidates = [m for m in available if m not in skip]
        prefs = [
            "gemini-3.5-flash-lite",
            "gemini-3.5-flash",
            "gemini-3-flash",
            "gemini-flash-latest",
            "gemini-flash-lite-latest",
            "gemini-2.5-flash-lite",
            "gemini-2.5-flash",
        ]
        for pref in prefs:
            for m in candidates:
                if m == pref:
                    return m
            for m in candidates:
                if m.startswith(pref) and "preview" not in m:
                    return m
        flash = [m for m in candidates if "flash" in m.lower()]
        return flash[0] if flash else (candidates[0] if candidates else None)

    def test_connection(self) -> str:
        key = resolve_gemini_key(self.api_key)
        if not key:
            raise GeminiError("No Gemini API key entered.")
        tried = set()
        last_err: Optional[GeminiError] = None
        available: List[str] = []

        for _ in range(5):
            tried.add(self.model)
            try:
                resp = self.generate(
                    contents=[{"role": "user", "parts": [{"text": "Reply with just: OK"}]}],
                    temperature=0.0,
                    timeout=12.0,
                )
                parts = (((resp.get("candidates") or [{}])[0].get("content") or {}).get("parts")) or []
                return "".join(str(p.get("text", "")) for p in parts).strip() or "Connected"
            except GeminiError as exc:
                last_err = exc
                msg = str(exc)
                if "404" not in msg:
                    raise
                suggested = re.findall(r"use models/([a-zA-Z0-9._-]+)", msg)
                next_model = next((s for s in suggested if s not in tried), None)
                if not next_model:
                    if not available:
                        available = self.list_models()
                    next_model = self.pick_best_flash_model(available, exclude=tried)
                if not next_model:
                    raise
                self.model = next_model

        raise last_err or GeminiError("No working Gemini model found for this key.")

    def generate(
        self,
        contents: List[Dict[str, Any]],
        system_prompt: str = "",
        tools: Optional[List[Dict[str, Any]]] = None,
        temperature: float = 0.2,
        timeout: float = 30.0,
    ) -> Dict[str, Any]:
        key = resolve_gemini_key(self.api_key)
        if not key:
            raise GeminiError("Gemini API key is missing.")

        url = f"{GEMINI_API_BASE}/{self.model}:generateContent?key={key}"
        payload: Dict[str, Any] = {
            "contents": contents,
            "generationConfig": {"temperature": float(temperature)},
        }
        if system_prompt:
            payload["systemInstruction"] = {"parts": [{"text": system_prompt}]}
        if tools:
            payload["tools"] = tools

        last_exc: Optional[Exception] = None
        for attempt in range(2):
            try:
                r = self._session.post(url, json=payload, timeout=timeout)
            except (requests.ConnectionError, requests.Timeout) as exc:
                last_exc = exc
                if attempt == 0:
                    time.sleep(0.35)
                    continue
                raise GeminiError(f"Could not reach Gemini API: {exc}") from exc
            except Exception as exc:
                raise GeminiError(f"Gemini request failed: {exc}") from exc

            if r.status_code in (500, 502, 503, 504) and attempt == 0:
                time.sleep(0.4)
                continue
            if r.status_code == 400:
                try:
                    msg = r.json().get("error", {}).get("message", r.text)
                except Exception:
                    msg = r.text
                raise GeminiError(f"Gemini rejected the request: {msg[:180]}")
            if r.status_code in (401, 403):
                raise GeminiError("Invalid or unauthorized Gemini API key.")
            if r.status_code == 429:
                raise GeminiError("Gemini rate limit hit.")
            if r.status_code >= 400:
                try:
                    msg = r.json().get("error", {}).get("message", r.text)
                except Exception:
                    msg = r.text
                raise GeminiError(f"Gemini API error ({r.status_code}): {str(msg)[:180]}")
            return r.json()

        raise GeminiError(f"Gemini request failed: {last_exc}")

    def generate_vision_text(
        self,
        prompt: str,
        jpeg_b64: str,
        system_prompt: str = "",
        temperature: float = 0.1,
        timeout: float = 25.0,
    ) -> str:
        contents = [
            {
                "role": "user",
                "parts": [
                    {"text": prompt},
                    {"inlineData": {"mimeType": "image/jpeg", "data": jpeg_b64}},
                ],
            }
        ]
        resp = self.generate(
            contents=contents,
            system_prompt=system_prompt,
            temperature=temperature,
            timeout=timeout,
        )
        parts = (((resp.get("candidates") or [{}])[0].get("content") or {}).get("parts")) or []
        return "".join(str(p.get("text", "")) for p in parts).strip()
