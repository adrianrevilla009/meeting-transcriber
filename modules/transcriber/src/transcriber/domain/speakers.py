"""Quién habla. Cada trozo de audio se separa en voces por su cuenta; aquí se reconoce si ya se habían oído antes."""

import math
from collections.abc import Sequence
from dataclasses import dataclass

from transcriber.domain.models import LABELS, Segment

SAME_VOICE = 0.45  # parecido (coseno) desde el que dos voces son la misma persona
MIN_SECONDS = 1.5  # con menos voz no se da de alta a nadie: la huella no es fiable


@dataclass(frozen=True)
class Voice:
    """Una voz dentro de un trozo: cuándo habla (segundos desde el inicio del trozo) y su huella."""

    turns: tuple[tuple[float, float], ...]
    print: tuple[float, ...]

    @property
    def seconds(self) -> float:
        return sum(end - start for start, end in self.turns)


@dataclass(frozen=True)
class Speaker:
    number: int  # 1, 2, 3… según van apareciendo en la reunión
    name: str = ""  # el que le ponga quien usa la herramienta
    voiceprint: tuple[float, ...] = ()  # se olvida al terminar de transcribir

    @property
    def label(self) -> str:
        return self.name or f"Persona {self.number}"


def _unit(v: Sequence[float]) -> list[float]:
    size = math.sqrt(sum(x * x for x in v)) or 1.0
    return [x / size for x in v]


def _likeness(a: Sequence[float], b: Sequence[float]) -> float:
    return sum(x * y for x, y in zip(_unit(a), _unit(b), strict=True))


def recognize(voices: Sequence[Voice], known: Sequence[Speaker]) -> tuple[list[int | None], list[Speaker]]:
    """El número de persona de cada voz, y las personas conocidas ya con lo aprendido de este trozo."""
    people = {s.number: s for s in known}
    numbers: list[int | None] = [None] * len(voices)
    for i in sorted(range(len(voices)), key=lambda i: -voices[i].seconds):  # primero las huellas más fiables
        voice = voices[i]
        heard = {n: _likeness(voice.print, s.voiceprint) for n, s in people.items() if s.voiceprint}
        best = max(heard, key=lambda n: heard[n], default=None)
        if best is not None and heard[best] >= SAME_VOICE:
            number, before = best, people[best]
        elif voice.seconds >= MIN_SECONDS:
            number = max(people, default=0) + 1
            before = Speaker(number)
        else:
            continue
        # La huella de una persona es la suma de lo oído, y pesa más lo que duró más.
        learned = [x * voice.seconds for x in _unit(voice.print)]
        total = [a + b for a, b in zip(before.voiceprint, learned, strict=True)] if before.voiceprint else learned
        people[number] = Speaker(number, before.name, tuple(total))
        numbers[i] = number
    return numbers, list(people.values())


def who(start: float, end: float, voices: Sequence[Voice], numbers: Sequence[int | None]) -> int | None:
    """La persona que más habla entre esos dos momentos."""
    spoken: dict[int, float] = {}
    for voice, number in zip(voices, numbers, strict=True):
        if number is not None:
            shared = sum(max(0.0, min(end, b) - max(start, a)) for a, b in voice.turns)
            spoken[number] = spoken.get(number, 0.0) + shared
    best = max(spoken, key=lambda n: spoken[n], default=None)
    return best if best is not None and spoken[best] > 0 else None


def label(segment: Segment, speakers: Sequence[Speaker]) -> str:
    """Cómo se llama a quien dice esa frase. Con una sola voz sin nombre, «Otros» dice lo mismo y es más claro."""
    found = next((s for s in speakers if s.number == segment.speaker), None)
    if found and (found.name or len(speakers) > 1):
        return found.label
    return LABELS.get(segment.source, "")
