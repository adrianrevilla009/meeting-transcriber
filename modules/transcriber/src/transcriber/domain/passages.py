"""Trozos de conversación para buscar por significado: una frase suelta («sí, el jueves») no dice de qué se habla."""

from collections.abc import Sequence
from dataclasses import dataclass

from transcriber.domain.models import Segment

MAX_CHARS = 500


@dataclass(frozen=True)
class Passage:
    segment_id: int  # la primera frase: ahí lleva el resultado
    text: str


def split(segments: Sequence[Segment]) -> list[Passage]:
    """Frases seguidas hasta unos 500 caracteres. La última de cada trozo abre también el siguiente."""
    passages: list[Passage] = []
    current: list[Segment] = []
    fresh = 0  # frases de `current` que aún no están en ningún trozo
    for s in segments:
        if current and sum(len(x.text) for x in current) + len(s.text) > MAX_CHARS:
            passages.append(_join(current))
            current, fresh = current[-1:], 0
        current.append(s)
        fresh += 1
    if fresh:
        passages.append(_join(current))
    return passages


def _join(segments: Sequence[Segment]) -> Passage:
    return Passage(segments[0].id, " ".join(s.text for s in segments))
