"""Caso de uso: resumir una reunión (por ventanas si es larga). El LLM NUNCA reescribe la transcripción:
solo genera un resumen aparte; los segmentos originales no se tocan."""

import logging
from collections.abc import Sequence

from transcriber.application.ports import AnalyzerPort
from transcriber.config import get_settings
from transcriber.domain.models import Segment

log = logging.getLogger(__name__)


def windows(segments: Sequence[Segment], max_chars: int) -> list[str]:
    out: list[str] = []
    cur: list[str] = []
    size = 0
    for s in segments:
        line = s.text
        if size + len(line) > max_chars and cur:
            out.append("\n".join(cur))
            cur, size = cur[-2:], sum(len(x) for x in cur[-2:])  # solape de 2 segmentos
        cur.append(line)
        size += len(line)
    if cur:
        out.append("\n".join(cur))
    return out


def summarize(segments: Sequence[Segment], analyzer: AnalyzerPort) -> str | None:
    """Resumen de la transcripción, o None si no hay nada que resumir."""
    parts = windows(segments, get_settings().analysis_window_chars)
    partials = [p for w in parts if (p := analyzer.summarize(w).strip())]
    summary = partials[0] if len(partials) == 1 else analyzer.merge(partials) if partials else ""
    log.info("Resumen generado (%s ventanas)", len(parts))
    return summary.strip() or None
