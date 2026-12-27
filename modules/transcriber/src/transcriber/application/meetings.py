"""Casos de uso que pide quien usa la herramienta: grabar, terminar, reintentar, resumir otra vez y borrar."""

from collections.abc import Callable

from transcriber.application.runtime import Runtime
from transcriber.domain.errors import MeetingNotFound, NotAllowedNow
from transcriber.domain.models import Chunk, Meeting, MeetingStatus, utcnow


def get(rt: Runtime, meeting_id: int) -> Meeting:
    meeting = rt.meetings.get(meeting_id)
    if meeting is None:
        raise MeetingNotFound
    return meeting


def add_chunk(
    rt: Runtime, meeting_id: int, source: str, seq: int, offset_seconds: float, suffix: str, read: Callable[[], bytes]
) -> Chunk:
    """Guarda un trozo de audio. Enviarlo dos veces lo guarda una sola vez."""
    meeting = get(rt, meeting_id)
    if known := rt.meetings.find_chunk(meeting_id, source, seq):
        return known  # reintento de un trozo que ya llegó
    if meeting.status != MeetingStatus.recording:
        raise NotAllowedNow("La reunión ya no admite audio")
    data = read()
    path = rt.audio.path_for(meeting_id, seq, source, suffix)
    path.write_bytes(data)
    return rt.meetings.add_chunk(meeting_id, source, seq, offset_seconds, str(path))


def finish(rt: Runtime, meeting_id: int) -> Meeting:
    get(rt, meeting_id)
    rt.meetings.finish(meeting_id, utcnow())
    return get(rt, meeting_id)


def summarize_again(rt: Runtime, meeting_id: int) -> Meeting:
    """El resumen lo hace el worker cuando la transcripción esté completa."""
    if get(rt, meeting_id).status == MeetingStatus.recording:
        raise NotAllowedNow("La reunión sigue en curso")
    rt.jobs.request_summary(meeting_id)
    return get(rt, meeting_id)


def retry(rt: Runtime, meeting_id: int) -> Meeting:
    get(rt, meeting_id)
    if not rt.jobs.retry_failed(meeting_id):
        raise NotAllowedNow("No hay fragmentos que reintentar")
    return get(rt, meeting_id)


def delete(rt: Runtime, meeting_id: int) -> None:
    get(rt, meeting_id)
    for path in rt.meetings.delete(meeting_id):
        rt.audio.delete(path)
