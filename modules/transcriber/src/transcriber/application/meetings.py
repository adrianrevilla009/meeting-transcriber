"""Casos de uso que pide quien usa la herramienta: grabar, terminar, reintentar, resumir otra vez y borrar."""

from collections.abc import Callable

from transcriber.application.export import export
from transcriber.application.runtime import Runtime
from transcriber.domain.errors import ItemNotFound, LineNotFound, MeetingNotFound, NotAllowedNow, SpeakerNotFound
from transcriber.domain.models import Chunk, Meeting, MeetingStatus, Segment, utcnow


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


def _export_again(rt: Runtime, meeting: Meeting) -> None:
    if meeting.status == MeetingStatus.done:  # antes de eso aún no se ha exportado
        export(rt, meeting)


def rename(rt: Runtime, meeting_id: int, title: str | None, project: str | None) -> Meeting:
    now = get(rt, meeting_id)
    rt.meetings.rename(
        meeting_id, now.title if title is None else title.strip(), now.project if project is None else project.strip()
    )
    meeting = get(rt, meeting_id)
    _export_again(rt, meeting)
    return meeting


def correct(rt: Runtime, meeting_id: int, segment_id: int, text: str | None) -> Segment:
    """Corrige una frase mal transcrita; `None` recupera la original, que nunca se pierde."""
    meeting = get(rt, meeting_id)
    segment = rt.meetings.correct(meeting_id, segment_id, text)
    if segment is None:
        raise LineNotFound
    _export_again(rt, meeting)
    return segment


def name_speaker(rt: Runtime, meeting_id: int, number: int, name: str) -> None:
    meeting = get(rt, meeting_id)
    if not rt.meetings.name_speaker(meeting_id, number, name.strip()):
        raise SpeakerNotFound
    _export_again(rt, meeting)


def mark_item(rt: Runtime, meeting_id: int, item_id: int, done: bool) -> None:
    meeting = get(rt, meeting_id)
    if not rt.meetings.mark_item(meeting_id, item_id, done):
        raise ItemNotFound
    _export_again(rt, meeting)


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
