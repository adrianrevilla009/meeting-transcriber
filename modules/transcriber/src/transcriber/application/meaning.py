"""Buscar por significado: preparar las reuniones terminadas y encontrar lo más parecido a lo que se pregunta."""

import logging
import time
from itertools import batched

from transcriber.application.ports import EmbedderUnavailable
from transcriber.application.runtime import Runtime
from transcriber.domain.errors import NotAvailable
from transcriber.domain.models import SearchFilter, SearchHit
from transcriber.domain.passages import split

log = logging.getLogger(__name__)
BATCH = 32
PAUSE_SECONDS = 300.0  # si falta el modelo, no se insiste a cada momento


def index_next(rt: Runtime) -> bool:
    """Prepara una reunión: las nuevas, las corregidas y las de antes de cambiar de modelo. Devuelve si había alguna."""
    embedder = rt.embedder()
    if embedder is None or time.monotonic() < rt.index_paused_until:
        return False
    meeting = rt.meetings.not_indexed(embedder.model)
    if meeting is None:
        return False
    passages = split(rt.meetings.transcript(meeting.id))
    try:
        vectors = [v for some in batched(passages, BATCH) for v in embedder.documents([p.text for p in some])]
    except EmbedderUnavailable as e:
        rt.index_paused_until = time.monotonic() + PAUSE_SECONDS
        log.warning("La búsqueda por significado no está disponible: %s", e)
        return False
    if split(rt.meetings.transcript(meeting.id)) != passages:
        return True  # se corrigió una frase mientras tanto: la siguiente vuelta la prepara con el texto nuevo
    rt.meetings.save_passages(meeting.id, embedder.model, list(zip(passages, vectors, strict=True)))
    log.info("Reunión %s preparada para buscar por significado (%s trozos)", meeting.id, len(passages))
    return True


def search(rt: Runtime, query: str, where: SearchFilter, limit: int) -> list[SearchHit]:
    embedder = rt.embedder()
    if embedder is None:
        raise NotAvailable("La búsqueda por significado está desactivada (MT_EMBEDDING_MODEL)")
    try:
        vector = embedder.query(query)
    except EmbedderUnavailable as e:
        raise NotAvailable(str(e)) from e
    return rt.meetings.search_meaning(embedder.model, vector, where, limit)
