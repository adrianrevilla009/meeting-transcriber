"""Casos de uso del procesamiento: transcribir trozos pendientes, finalizar reuniones, resumir y exportar .md.
Los adaptadores de entrada (worker, API) los invocan pasándoles el `Runtime`."""

import logging
from datetime import timedelta
from pathlib import Path
from typing import Any, cast

from sqlalchemy import CursorResult, and_, exists, or_, select, update
from sqlalchemy.orm import Session

from transcriber.application.analysis import summarize_meeting
from transcriber.application.export import export_meeting
from transcriber.application.leases import Heartbeat, expired, new_owner
from transcriber.application.ports import AudioStorePort
from transcriber.application.runtime import Runtime
from transcriber.config import get_settings
from transcriber.domain.models import Chunk, ChunkStatus, Meeting, MeetingStatus, Segment, utcnow
from transcriber.domain.transcription import RawSegment

log = logging.getLogger("pipeline")


class AudioMissing(RuntimeError):
    """No hay nada que reintentar."""


def claim_chunk(session: Session) -> Chunk | None:
    """Reserva el siguiente trozo: uno pendiente, o uno cuyo worker dejó de dar señales de vida."""
    s = get_settings()
    while True:
        now = utcnow()
        # SKIP LOCKED: varios workers pueden convivir sin pisarse (Postgres). SQLite lo ignora.
        chunk = session.scalars(
            select(Chunk)
            .where(
                or_(
                    and_(
                        Chunk.status == ChunkStatus.pending,
                        or_(Chunk.available_at.is_(None), Chunk.available_at <= now),
                    ),
                    and_(Chunk.status == ChunkStatus.processing, expired(Chunk.claimed_at, now)),
                )
            )
            .order_by(Chunk.id)
            .limit(1)
            .with_for_update(skip_locked=True)
        ).first()
        if chunk is None:
            session.rollback()
            return None
        if chunk.attempts >= s.max_attempts:  # tumba al worker una y otra vez: no se insiste más
            chunk.status = ChunkStatus.failed
            chunk.error = "El proceso se interrumpió varias veces con este trozo"
            session.commit()
            continue
        chunk.status = ChunkStatus.processing
        chunk.attempts += 1
        chunk.claimed_at = now
        chunk.claimed_by = new_owner()
        session.commit()
        return chunk


def process_chunk(session: Session, chunk: Chunk, rt: Runtime) -> None:
    chunk_id, owner, path = chunk.id, chunk.claimed_by, chunk.path
    try:
        if path is None:
            raise AudioMissing("El audio del trozo ya no existe")
        with Heartbeat(rt.session, Chunk.claimed_at, Chunk.id == chunk_id, Chunk.claimed_by == owner):
            found = rt.transcriber().transcribe(Path(path))
        # Solo guarda quien sigue teniendo el arriendo: si caducó, otro worker ya lo está haciendo.
        kept = session.execute(
            update(Chunk)
            .where(Chunk.id == chunk_id, Chunk.claimed_by == owner)
            .values(status=ChunkStatus.done, processed_at=utcnow(), claimed_by=None, error=None)
        )
        if cast("CursorResult[Any]", kept).rowcount == 0:
            session.rollback()
            log.warning("El trozo %s ya no es de este worker: se descarta el resultado", chunk_id)
            return
        session.add_all(_segment(chunk, r) for r in found)
        session.commit()
    except Exception as exc:
        log.exception("Fallo transcribiendo trozo %s", chunk_id)
        session.rollback()
        _failed(session, chunk_id, owner, exc)
        return
    # El audio se borra después de guardar el texto: un fallo entre medias no pierde nada (lo recoge la purga).
    if get_settings().audio_retention_days <= 0:
        rt.audio.delete(path)
        session.execute(update(Chunk).where(Chunk.id == chunk_id).values(path=None))
        session.commit()


def _segment(chunk: Chunk, r: RawSegment) -> Segment:
    s = get_settings()
    low = (r.avg_logprob is not None and r.avg_logprob < s.min_avg_logprob) or (
        r.no_speech_prob is not None and r.no_speech_prob > s.max_no_speech_prob
    )
    return Segment(
        meeting_id=chunk.meeting_id,
        chunk_id=chunk.id,
        source=chunk.source,
        start=chunk.offset_seconds + r.start,
        end=chunk.offset_seconds + r.end,
        text=r.text,
        avg_logprob=r.avg_logprob,
        no_speech_prob=r.no_speech_prob,
        low_confidence=low,
    )


def _failed(session: Session, chunk_id: int, owner: str | None, exc: Exception) -> None:
    """Vuelve a la cola para más tarde o, agotados los intentos, queda fallido (se puede reintentar a mano)."""
    s = get_settings()
    chunk = session.get(Chunk, chunk_id, populate_existing=True)
    if chunk is None or chunk.claimed_by != owner:  # reunión borrada, o ya lo tiene otro worker
        return
    again = chunk.attempts < s.max_attempts and not isinstance(exc, AudioMissing)
    chunk.status = ChunkStatus.pending if again else ChunkStatus.failed
    chunk.available_at = utcnow() + timedelta(seconds=s.retry_seconds * chunk.attempts) if again else None
    chunk.claimed_by = None
    chunk.error = str(exc)[:500]
    session.commit()


def retry_failed_chunks(session: Session, meeting: Meeting) -> int:
    """Devuelve a la cola los trozos fallidos que conservan su audio y, si la había, reabre la transcripción."""
    chunks = session.scalars(
        select(Chunk).where(
            Chunk.meeting_id == meeting.id, Chunk.status == ChunkStatus.failed, Chunk.path.is_not(None)
        )
    ).all()
    for c in chunks:
        c.status, c.attempts, c.available_at, c.error = ChunkStatus.pending, 0, None, None
    if chunks and meeting.status == MeetingStatus.done:
        meeting.status = MeetingStatus.finished
        request_analysis(meeting)
    session.commit()
    return len(chunks)


def finalize_ready_meetings(session: Session) -> int:
    """Reuniones terminadas sin trozos abiertos: pasan a `done` y exportan ya la transcripción."""
    is_open = exists().where(
        Chunk.meeting_id == Meeting.id, Chunk.status.in_([ChunkStatus.pending, ChunkStatus.processing])
    )
    ready = session.scalars(select(Meeting).where(Meeting.status == MeetingStatus.finished, ~is_open)).all()
    for m in ready:
        m.status = MeetingStatus.done
        session.commit()
        export_meeting(session, m)  # disponible aunque luego falle el LLM
    return len(ready)


def request_analysis(meeting: Meeting) -> None:
    """Pide un resumen (nuevo). Si había uno en marcha pierde el arriendo y su resultado se descarta."""
    meeting.analysis_status = "pending"
    meeting.analysis_attempts = 0
    meeting.analysis_claimed_by = None


def claim_analysis(session: Session) -> Meeting | None:
    while True:
        now = utcnow()
        meeting = session.scalars(
            select(Meeting)
            .where(
                Meeting.status == MeetingStatus.done,
                or_(
                    Meeting.analysis_status == "pending",
                    and_(Meeting.analysis_status == "running", expired(Meeting.analysis_claimed_at, now)),
                ),
            )
            .order_by(Meeting.id)
            .limit(1)
            .with_for_update(skip_locked=True)
        ).first()
        if meeting is None:
            session.rollback()
            return None
        if meeting.analysis_attempts >= get_settings().max_attempts:
            meeting.analysis_status = "failed"
            meeting.analysis_error = "El resumen se interrumpió varias veces"
            session.commit()
            continue
        meeting.analysis_status = "running"
        meeting.analysis_attempts += 1
        meeting.analysis_claimed_at = now
        meeting.analysis_claimed_by = new_owner()
        session.commit()
        return meeting


def process_analysis(session: Session, meeting: Meeting, rt: Runtime) -> None:
    meeting_id, owner = meeting.id, meeting.analysis_claimed_by
    values: dict[str, object]
    try:
        analyzer = rt.analyzer()
        if analyzer is None:
            values = {"analysis_status": "skipped"}
        else:
            with Heartbeat(
                rt.session, Meeting.analysis_claimed_at, Meeting.id == meeting_id, Meeting.analysis_claimed_by == owner
            ):
                summary = summarize_meeting(session, meeting_id, analyzer)
            values = {"analysis_status": "done", "analysis_error": None, "summary": summary}
    except Exception as exc:
        log.exception("Fallo en el análisis de la reunión %s", meeting_id)
        session.rollback()
        values = {"analysis_status": "failed", "analysis_error": str(exc)[:500]}
    # Si se borró la reunión o se pidió otro resumen mientras tanto, no hay fila que actualizar.
    kept = session.execute(
        update(Meeting)
        .where(Meeting.id == meeting_id, Meeting.analysis_claimed_by == owner)
        .values(**values, analysis_claimed_by=None)
    )
    session.commit()
    if cast("CursorResult[Any]", kept).rowcount:
        session.refresh(meeting)
        export_meeting(session, meeting)


def purge_expired_audio(session: Session, audio: AudioStorePort) -> int:
    """Borra el audio ya transcrito cuando supera la retención configurada (0 días: en cuanto se transcribe)."""
    limit = utcnow() - timedelta(days=max(get_settings().audio_retention_days, 0))
    rows = session.scalars(
        select(Chunk).where(Chunk.status == ChunkStatus.done, Chunk.path.is_not(None), Chunk.processed_at < limit)
    ).all()
    for c in rows:
        audio.delete(c.path)
        c.path = None
    session.commit()
    return len(rows)


def run_transcription(session: Session, rt: Runtime) -> bool:
    """Una vuelta de transcripción. Devuelve si había trabajo."""
    chunk = claim_chunk(session)
    if chunk:
        process_chunk(session, chunk, rt)
        return True
    finalized = finalize_ready_meetings(session)
    purge_expired_audio(session, rt.audio)
    return bool(finalized)


def run_analysis(session: Session, rt: Runtime) -> bool:
    """Una vuelta de resúmenes. Va en su propio hilo: un resumen largo no detiene la transcripción."""
    meeting = claim_analysis(session)
    if meeting is None:
        return False
    process_analysis(session, meeting, rt)
    return True


def run_once(session: Session, rt: Runtime) -> bool:
    return run_transcription(session, rt) or run_analysis(session, rt)
