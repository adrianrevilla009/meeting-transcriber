"""Casos de uso del procesamiento: transcribir trozos pendientes, cerrar reuniones, resumir y exportar .md.
El worker los invoca pasándoles el `Runtime`."""

import logging
from datetime import timedelta
from pathlib import Path

from transcriber.application.analysis import extract, summarize
from transcriber.application.export import export
from transcriber.application.leases import Heartbeat
from transcriber.application.meaning import index_next
from transcriber.application.ports import ChunkJob, SummaryJob
from transcriber.application.runtime import Runtime
from transcriber.config import get_settings
from transcriber.domain.models import AnalysisStatus, Chunk, NewItem, NewSegment, utcnow
from transcriber.domain.speakers import Voice, recognize, who
from transcriber.domain.transcription import RawSegment

log = logging.getLogger("pipeline")


class AudioMissing(RuntimeError):
    """No hay nada que reintentar."""


# ------------------------------------------------------------------ transcripción
def claim_chunk(rt: Runtime) -> ChunkJob | None:
    """Reserva el siguiente trozo: uno pendiente, o uno cuyo worker dejó de dar señales de vida."""
    s, now = get_settings(), utcnow()
    return rt.jobs.claim_chunk(now, now - timedelta(seconds=s.worker_lease_seconds), s.max_attempts)


def process_chunk(job: ChunkJob, rt: Runtime) -> None:
    chunk = job.chunk
    try:
        if chunk.path is None:
            raise AudioMissing("El audio del trozo ya no existe")
        with Heartbeat(lambda: rt.jobs.renew_chunk(job, utcnow())):
            found = rt.transcriber().transcribe(Path(chunk.path))
            voices = _voices(chunk, rt) if found else []
        numbers, speakers = recognize(voices, rt.meetings.speakers(chunk.meeting_id)) if voices else ([], [])
        segments = [_segment(chunk, r, who(r.start, r.end, voices, numbers)) for r in found]
        if not rt.jobs.complete_chunk(job, segments, utcnow(), speakers):
            log.warning("El trozo %s ya no es de este worker: se descarta el resultado", chunk.id)
            return
    except Exception as exc:
        log.exception("Fallo transcribiendo trozo %s", chunk.id)
        _reject(job, exc, rt)
        return
    # El audio se borra después de guardar el texto: un fallo entre medias no pierde nada (lo recoge la purga).
    if get_settings().audio_retention_days <= 0:
        rt.audio.delete(chunk.path)
        rt.jobs.forget_audio([chunk.id])


def _voices(chunk: Chunk, rt: Runtime) -> list[Voice]:
    """Quién habla en el trozo. El micrófono es siempre una persona; y si esto falla, la transcripción vale igual."""
    if chunk.source == "mic" or chunk.path is None:
        return []
    try:
        diarizer = rt.diarizer()
        return diarizer.voices(Path(chunk.path)) if diarizer else []
    except Exception:
        log.exception("No se pudo distinguir quién habla en el trozo %s", chunk.id)
        return []


def _segment(chunk: Chunk, r: RawSegment, speaker: int | None) -> NewSegment:
    s = get_settings()
    low = (r.avg_logprob is not None and r.avg_logprob < s.min_avg_logprob) or (
        r.no_speech_prob is not None and r.no_speech_prob > s.max_no_speech_prob
    )
    return NewSegment(
        start=chunk.offset_seconds + r.start,
        end=chunk.offset_seconds + r.end,
        text=r.text,
        avg_logprob=r.avg_logprob,
        no_speech_prob=r.no_speech_prob,
        low_confidence=low,
        speaker=speaker,
    )


def _reject(job: ChunkJob, exc: Exception, rt: Runtime) -> None:
    """Vuelve a la cola para más tarde o, agotados los intentos, queda fallido (se puede reintentar a mano)."""
    s = get_settings()
    again = job.chunk.attempts < s.max_attempts and not isinstance(exc, AudioMissing)
    retry_at = utcnow() + timedelta(seconds=s.retry_seconds * job.chunk.attempts) if again else None
    rt.jobs.reject_chunk(job, str(exc)[:500], retry_at)


def close_meetings(rt: Runtime) -> int:
    """Reuniones terminadas sin trozos abiertos: exportan ya la transcripción, aunque luego falle el LLM."""
    ready = rt.jobs.close_transcribed()
    for meeting in ready:
        export(rt, meeting)
    return len(ready)


def purge_expired_audio(rt: Runtime) -> int:
    """Borra el audio ya transcrito cuando supera la retención configurada (0 días: en cuanto se transcribe)."""
    limit = utcnow() - timedelta(days=max(get_settings().audio_retention_days, 0))
    chunks = rt.jobs.audio_done_before(limit)
    for chunk in chunks:
        rt.audio.delete(chunk.path)
    if chunks:
        rt.jobs.forget_audio([c.id for c in chunks])
    return len(chunks)


# ------------------------------------------------------------------ resumen
def claim_summary(rt: Runtime) -> SummaryJob | None:
    s, now = get_settings(), utcnow()
    return rt.jobs.claim_summary(now, now - timedelta(seconds=s.worker_lease_seconds), s.max_attempts)


def process_summary(job: SummaryJob, rt: Runtime) -> None:
    meeting_id = job.meeting.id
    summary = error = None
    items: list[NewItem] = []
    try:
        analyzer = rt.analyzer()
        if analyzer is None:
            status = AnalysisStatus.skipped
        else:
            with Heartbeat(lambda: rt.jobs.renew_summary(job, utcnow())):
                segments = rt.meetings.transcript(meeting_id)
                summary = summarize(segments, analyzer)
                items = extract(segments, analyzer, rt.meetings.speakers(meeting_id))
            status = AnalysisStatus.done
    except Exception as exc:
        log.exception("Fallo en el análisis de la reunión %s", meeting_id)
        status, error = AnalysisStatus.failed, str(exc)[:500]
    # Si se borró la reunión o se pidió otro resumen mientras tanto, no se guarda.
    meeting = rt.jobs.complete_summary(job, status, summary, error, items)
    if meeting:
        export(rt, meeting)


# ------------------------------------------------------------------ vueltas del worker
def run_transcription(rt: Runtime) -> bool:
    """Una vuelta de transcripción. Devuelve si había trabajo."""
    job = claim_chunk(rt)
    if job:
        process_chunk(job, rt)
        return True
    closed = close_meetings(rt)
    purge_expired_audio(rt)
    return bool(closed)


def run_analysis(rt: Runtime) -> bool:
    """Una vuelta de resúmenes y, si no hay, de búsqueda por significado. Va en su propio hilo: un resumen largo no
    detiene la transcripción."""
    job = claim_summary(rt)
    if job is None:
        return index_next(rt)
    process_summary(job, rt)
    return True


def run_once(rt: Runtime) -> bool:
    return run_transcription(rt) or run_analysis(rt)
