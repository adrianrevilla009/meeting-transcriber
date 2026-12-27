from collections.abc import Sequence
from typing import ClassVar

from transcriber.domain.text import fold


class FakeEmbedder:
    """Para tests: cada tema es una dimensión, así que dos palabras del mismo tema «significan» lo mismo."""

    model = "fake"
    topics: ClassVar[list[set[str]]] = [{"dinero", "presupuesto", "coste"}, {"viaje", "avion", "hotel"}]

    def documents(self, texts: Sequence[str]) -> list[list[float]]:
        return [self.query(t) for t in texts]

    def query(self, text: str) -> list[float]:
        words = set(fold(text).replace(".", " ").split())
        return [0.1, *(float(len(words & topic)) for topic in self.topics)]
