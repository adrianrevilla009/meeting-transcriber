"""Vectores de significado con Ollama (/api/embed), en local como el resumen."""

from collections.abc import Sequence

import httpx

from transcriber.application.ports import EmbedderUnavailable
from transcriber.config import get_settings


class OllamaEmbedder:
    def __init__(self) -> None:
        s = get_settings()
        self.model = s.embedding_model
        self._url = f"{s.ollama_url}/api/embed"
        # EmbeddingGemma distingue lo que se busca de dónde se busca; otros modelos no usan estos textos.
        gemma = self.model.startswith("embeddinggemma")
        self._query = "task: search result | query: {}" if gemma else "{}"
        self._document = "title: none | text: {}" if gemma else "{}"

    def documents(self, texts: Sequence[str]) -> list[list[float]]:
        return self._embed([self._document.format(t) for t in texts], timeout=300)

    def query(self, text: str) -> list[float]:
        return self._embed([self._query.format(text)], timeout=30)[0]

    def _embed(self, texts: list[str], timeout: float) -> list[list[float]]:
        try:
            response = httpx.post(self._url, json={"model": self.model, "input": texts}, timeout=timeout)
        except httpx.HTTPError as e:
            raise EmbedderUnavailable("Ollama no responde") from e
        if response.status_code == 404:
            raise EmbedderUnavailable(f"Falta el modelo: ollama pull {self.model}")
        if response.is_error:
            raise EmbedderUnavailable(f"Ollama respondió {response.status_code}")
        vectors: list[list[float]] = response.json()["embeddings"]
        return vectors
