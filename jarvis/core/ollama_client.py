from __future__ import annotations

import json
from typing import Any, Callable, Dict, List, Optional

import requests


class OllamaError(RuntimeError):
    """Raised when communicating with the local Ollama server fails."""


class OllamaClient:
    def __init__(self, host: str = "http://127.0.0.1:11434") -> None:
        self.host = host.rstrip("/")

    def set_host(self, host: str) -> None:
        self.host = host.rstrip("/")

    def is_running(self, timeout: float = 1.5) -> bool:
        try:
            r = requests.get(f"{self.host}/api/tags", timeout=timeout)
            return r.status_code == 200
        except Exception:
            return False

    def list_models(self, timeout: float = 3.0) -> List[str]:
        try:
            r = requests.get(f"{self.host}/api/tags", timeout=timeout)
            r.raise_for_status()
            data = r.json()
            return [m["name"] for m in data.get("models", []) if "name" in m]
        except Exception as exc:
            raise OllamaError(f"Could not reach Ollama at {self.host}: {exc}") from exc

    def pull_model(
        self,
        model: str,
        on_progress: Optional[Callable[[str, Optional[float]], None]] = None,
    ) -> None:
        try:
            with requests.post(
                f"{self.host}/api/pull",
                json={"name": model, "stream": True},
                stream=True,
                timeout=600,
            ) as resp:
                resp.raise_for_status()
                for line in resp.iter_lines(decode_unicode=True):
                    if not line:
                        continue
                    chunk = json.loads(line)
                    if "error" in chunk:
                        raise OllamaError(str(chunk["error"]))
                    status = str(chunk.get("status", "Pulling..."))
                    completed = chunk.get("completed")
                    total = chunk.get("total")
                    pct = (float(completed) / float(total) * 100.0) if (completed and total) else None
                    if on_progress:
                        on_progress(status, pct)
        except OllamaError:
            raise
        except Exception as exc:
            raise OllamaError(f"Failed to pull model '{model}': {exc}") from exc

    def chat(
        self,
        model: str,
        messages: List[Dict[str, Any]],
        tools: Optional[List[Dict[str, Any]]] = None,
        temperature: float = 0.3,
        timeout: float = 120.0,
    ) -> Dict[str, Any]:
        payload: Dict[str, Any] = {
            "model": model,
            "messages": messages,
            "stream": False,
            "keep_alive": "30m",
            "options": {"temperature": temperature},
        }
        if tools:
            payload["tools"] = tools

        try:
            r = requests.post(f"{self.host}/api/chat", json=payload, timeout=timeout)
            if r.status_code == 404:
                raise OllamaError(
                    f"Model '{model}' is not installed in Ollama. Open Settings to pull it or run: ollama pull {model}"
                )
            r.raise_for_status()
            return r.json()
        except OllamaError:
            raise
        except requests.ConnectionError as exc:
            raise OllamaError(
                f"Ollama is not running at {self.host}. Start Ollama and try again."
            ) from exc
        except Exception as exc:
            raise OllamaError(f"Ollama chat failed: {exc}") from exc
