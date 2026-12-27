"""Tareas, decisiones y fechas: solo valen si se dijeron. El LLM propone y aquí se comprueba contra la transcripción."""

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from transcriber.domain.models import ItemKind, NewItem, Segment
from transcriber.domain.text import fold

MIN_QUOTE_WORDS = 3  # una cita más corta («el jueves») aparece en cualquier sitio y no demuestra nada
MAX_LINES = 4  # una cita puede ocupar varias frases seguidas


@dataclass(frozen=True)
class RawItem:
    """Lo que propone el LLM, sin comprobar."""

    kind: str
    text: str
    quote: str
    owner: str | None = None
    due: str | None = None


def _words(text: str) -> list[str]:
    return re.findall(r"\w+", fold(text))


def _contains(words: Sequence[str], part: Sequence[str]) -> bool:
    return any(words[i : i + len(part)] == part for i in range(len(words) - len(part) + 1))


def find_quote(quote: str, segments: Sequence[Segment]) -> Segment | None:
    """La frase donde empieza la cita, palabra por palabra (sin mirar tildes, mayúsculas ni puntuación)."""
    wanted = _words(quote)
    if len(wanted) < MIN_QUOTE_WORDS:
        return next((s for s in segments if wanted and _words(s.text) == wanted), None)
    lines = [_words(s.text) for s in segments]
    for size in range(1, MAX_LINES + 1):
        for i in range(len(lines) - size + 1):
            if _contains([w for line in lines[i : i + size] for w in line], wanted):
                return segments[i]
    return None


def verified(proposed: Iterable[RawItem], segments: Sequence[Segment], names: Iterable[str] = ()) -> list[NewItem]:
    """Descarta lo que no tenga una cita literal. Quién y cuándo también tienen que haberse dicho."""
    said = [w for s in segments for w in _words(s.text)]
    known = {fold(n) for n in names}
    kept: dict[tuple[str, str], NewItem] = {}
    for raw in proposed:
        text = raw.text.strip()
        source = find_quote(raw.quote, segments)
        if raw.kind not in ItemKind or not text or source is None:
            continue
        owner = (raw.owner or "").strip()
        due = (raw.due or "").strip()
        item = NewItem(
            kind=ItemKind(raw.kind),
            text=text,
            quote=raw.quote.strip(),
            segment_id=source.id,
            owner=owner[:100] if owner and (fold(owner) in known or _contains(said, _words(owner))) else None,
            due=due[:100] if due and _contains(said, _words(due)) else None,
        )
        kept.setdefault((item.kind, fold(text)), item)
    return list(kept.values())
