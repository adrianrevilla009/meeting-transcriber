"""Adaptador de LLM local: Ollama (/api/chat). Para otro proveedor, otro adaptador que implemente AnalyzerPort."""

import json
from typing import Any

import httpx

from transcriber.application.ports import LlmStatus
from transcriber.application.prompts import EXTRACT_PROMPT, MERGE_PROMPT, SYSTEM_PROMPT, with_glossary
from transcriber.config import get_settings
from transcriber.domain.items import RawItem
from transcriber.domain.models import ItemKind

_TEXT = {"type": "string"}
_TEXT_OR_NULL = {"type": ["string", "null"]}
_FIELDS = {
    "kind": {"type": "string", "enum": list(ItemKind)},
    "text": _TEXT,
    "quote": _TEXT,
    "owner": _TEXT_OR_NULL,
    "due": _TEXT_OR_NULL,
}
# Ollama obliga al modelo a responder con esta forma.
ITEMS_SCHEMA = {
    "type": "object",
    "properties": {
        "items": {"type": "array", "items": {"type": "object", "properties": _FIELDS, "required": list(_FIELDS)}}
    },
    "required": ["items"],
}


class OllamaAnalyzer:
    def __init__(self):
        self.s = get_settings()

    def _chat(self, system: str, user: str, schema: dict[str, Any] | None = None) -> str:
        resp = httpx.post(
            f"{self.s.ollama_url}/api/chat",
            json={
                "model": self.s.ollama_model,
                "stream": False,
                **({"format": schema} if schema else {}),
                "options": {"temperature": 0, "num_ctx": self.s.ollama_num_ctx},
                "messages": [
                    {"role": "system", "content": system},
                    {"role": "user", "content": user},
                ],
            },
            timeout=self.s.ollama_timeout,
        )
        resp.raise_for_status()
        return str(resp.json()["message"]["content"]).strip()

    def summarize(self, transcript_window: str) -> str:
        return self._chat(with_glossary(SYSTEM_PROMPT), f"Transcripción:\n\n{transcript_window}")

    def merge(self, partial_summaries: list[str]) -> str:
        parts = "\n\n".join(f"--- Parte {i} ---\n{p}" for i, p in enumerate(partial_summaries, 1))
        return self._chat(with_glossary(MERGE_PROMPT), parts)

    def extract(self, transcript_window: str) -> list[RawItem]:
        answer = self._chat(with_glossary(EXTRACT_PROMPT), f"Transcripción:\n\n{transcript_window}", ITEMS_SCHEMA)
        try:
            return [RawItem(**{k: raw.get(k) for k in _FIELDS}) for raw in json.loads(answer)["items"]]
        except (KeyError, TypeError, AttributeError) as e:
            raise ValueError("La respuesta no tiene la forma pedida") from e


def ollama_status() -> LlmStatus:
    """¿Responde Ollama y está instalado el modelo configurado? (para el panel de estado)."""
    s = get_settings()
    try:
        r = httpx.get(f"{s.ollama_url}/api/tags", timeout=3)
        r.raise_for_status()
        names = {m["name"] for m in r.json().get("models", [])}
    except (httpx.HTTPError, ValueError, KeyError):
        return LlmStatus(reachable=False, model_installed=False)
    return LlmStatus(reachable=True, model_installed=s.ollama_model in names or f"{s.ollama_model}:latest" in names)
