from typing import ClassVar

from transcriber.domain.items import RawItem


class FakeAnalyzer:
    """Para tests: devuelve `script` como resumen de cada ventana, sin llamar a ningún LLM."""

    script: ClassVar[str] = ""
    items: ClassVar[list[RawItem]] = []

    def summarize(self, transcript_window: str) -> str:
        return self.script

    def merge(self, partial_summaries: list[str]) -> str:
        return "\n\n".join(partial_summaries)

    def extract(self, transcript_window: str) -> list[RawItem]:
        return self.items
