"""Repositorios sobre SQLAlchemy. Cada método abre su sesión y confirma: quien los usa no ve transacciones."""

import json
import uuid
from collections.abc import Callable, Sequence
from dataclasses import replace
from datetime import datetime
from typing import Any, cast

from sqlalchemy import (
    ColumnElement,
    CursorResult,
    Update,
    and_,
    case,
    delete,
    exists,
    func,
    literal_column,
    or_,
    select,
    update,
)
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import InstrumentedAttribute, Session

from transcriber.adapters.outbound.persistence.tables import (
    AuditRow,
    ChunkRow,
    ItemRow,
    MeetingRow,
    PassageRow,
    QuestionRow,
    SegmentRow,
    SpeakerRow,
)
from transcriber.adapters.outbound.persistence.vectors import distance
from transcriber.application.ports import ChunkJob, SummaryJob
from transcriber.domain.errors import MeetingNotFound
from transcriber.domain.models import (
    AnalysisStatus,
    Chunk,
    ChunkStatus,
    Item,
    ItemKind,
    Meeting,
    MeetingStatus,
    NewItem,
    NewSegment,
    Progress,
    Question,
    SearchFilter,
    SearchHit,
    Segment,
)
from transcriber.domain.passages import Passage
from transcriber.domain.speakers import Speaker
from transcriber.domain.text import fold

NewSession = Callable[[], Session]
_OPEN = (ChunkStatus.pending, ChunkStatus.processing)


def _changed(session: Session, statement: Update) -> bool:
    return cast("CursorResult[Any]", session.execute(statement)).rowcount > 0


def _abandoned(claimed_at: InstrumentedAttribute[datetime | None], before: datetime) -> ColumnElement[bool]:
    return or_(claimed_at.is_(None), claimed_at < before)


def _matches(query: str, dialect: str) -> ColumnElement[bool]:
    folded = func.mt_fold(SegmentRow.text)
    fragment = folded.contains(fold(query), autoescape=True)
    if dialect != "postgresql":
        return or_(fragment, and_(*(folded.contains(word, autoescape=True) for word in fold(query).split())))
    language: ColumnElement[Any] = literal_column("'mt_es'::regconfig")
    words = func.to_tsvector(language, SegmentRow.text).op("@@")(func.websearch_to_tsquery(language, query))
    return or_(words, fragment)


def _within(where: SearchFilter) -> list[ColumnElement[bool]]:
    conditions: list[ColumnElement[bool]] = []
    if where.project:
        conditions.append(MeetingRow.project == where.project)
    if where.since:
        conditions.append(MeetingRow.created_at >= where.since)
    if where.until:
        conditions.append(MeetingRow.created_at < where.until)
    return conditions


class SqlMeetings:
    def __init__(self, new_session: NewSession):
        self._new_session = new_session

    def create(self, title: str, project: str) -> Meeting:
        with self._new_session() as s:
            row = MeetingRow(title=title, project=project)
            s.add(row)
            s.commit()
            return row.to_domain()

    def get(self, meeting_id: int) -> Meeting | None:
        with self._new_session() as s:
            row = s.get(MeetingRow, meeting_id)
            return row.to_domain() if row else None

    def list_all(self, project: str | None = None) -> list[Meeting]:
        query = select(MeetingRow).order_by(MeetingRow.id.desc())
        if project:
            query = query.where(MeetingRow.project == project)
        with self._new_session() as s:
            return [row.to_domain() for row in s.scalars(query)]

    def progress(self, meeting_id: int) -> Progress:
        by_status = select(ChunkRow.status, func.count()).where(ChunkRow.meeting_id == meeting_id)
        lines = select(func.count()).select_from(SegmentRow).where(SegmentRow.meeting_id == meeting_id)
        with self._new_session() as s:
            counts = {row[0]: row[1] for row in s.execute(by_status.group_by(ChunkRow.status))}
            return Progress(
                chunks_pending=counts.get(ChunkStatus.pending, 0),
                chunks_processing=counts.get(ChunkStatus.processing, 0),
                chunks_done=counts.get(ChunkStatus.done, 0),
                chunks_failed=counts.get(ChunkStatus.failed, 0),
                segments=s.scalar(lines) or 0,
            )

    def rename(self, meeting_id: int, title: str, project: str) -> None:
        with self._new_session() as s:
            s.execute(update(MeetingRow).where(MeetingRow.id == meeting_id).values(title=title, project=project))
            s.commit()

    def finish(self, meeting_id: int, at: datetime) -> None:
        with self._new_session() as s:
            s.execute(
                update(MeetingRow)
                .where(MeetingRow.id == meeting_id, MeetingRow.status == MeetingStatus.recording)
                .values(status=MeetingStatus.finished, finished_at=at)
            )
            s.commit()

    def delete(self, meeting_id: int) -> list[str]:
        with self._new_session() as s:
            audio = select(ChunkRow.path).where(ChunkRow.meeting_id == meeting_id, ChunkRow.path.is_not(None))
            paths = [p for p in s.scalars(audio) if p]
            for table in (
                ItemRow,
                PassageRow,
                QuestionRow,
                SpeakerRow,
                SegmentRow,
                ChunkRow,
            ):  # SQLite no aplica el borrado en cascada
                s.execute(delete(table).where(table.meeting_id == meeting_id))
            s.execute(delete(MeetingRow).where(MeetingRow.id == meeting_id))
            s.commit()
            return paths

    def find_chunk(self, meeting_id: int, source: str, seq: int) -> Chunk | None:
        with self._new_session() as s:
            row = s.scalars(
                select(ChunkRow).where(
                    ChunkRow.meeting_id == meeting_id, ChunkRow.source == source, ChunkRow.seq == seq
                )
            ).first()
            return row.to_domain() if row else None

    def add_chunk(self, meeting_id: int, source: str, seq: int, offset_seconds: float, path: str) -> Chunk:
        with self._new_session() as s:
            row = ChunkRow(meeting_id=meeting_id, source=source, seq=seq, offset_seconds=offset_seconds, path=path)
            s.add(row)
            try:
                s.commit()
                return row.to_domain()
            except IntegrityError:
                s.rollback()
        winner = self.find_chunk(meeting_id, source, seq)
        if winner is None:  # la reunión se borró mientras llegaba el trozo
            raise MeetingNotFound
        return winner

    def transcript(self, meeting_id: int) -> list[Segment]:
        query = select(SegmentRow).where(SegmentRow.meeting_id == meeting_id).order_by(SegmentRow.start, SegmentRow.id)
        with self._new_session() as s:
            return [row.to_domain() for row in s.scalars(query)]

    def correct(self, meeting_id: int, segment_id: int, text: str | None) -> Segment | None:
        with self._new_session() as s:
            row = s.scalars(
                select(SegmentRow).where(SegmentRow.id == segment_id, SegmentRow.meeting_id == meeting_id)
            ).first()
            if row is None:
                return None
            original = row.text if row.original_text is None else row.original_text
            row.text = original if text is None else text
            row.original_text = None if row.text == original else original
            s.execute(update(MeetingRow).where(MeetingRow.id == meeting_id).values(indexed_with=None))
            s.commit()
            return row.to_domain()

    def items(self, meeting_id: int) -> list[Item]:
        query = (
            select(ItemRow, SegmentRow.start)
            .join(SegmentRow, SegmentRow.id == ItemRow.segment_id)
            .where(ItemRow.meeting_id == meeting_id)
            .order_by(SegmentRow.start, ItemRow.id)
        )
        with self._new_session() as s:
            return [
                Item(
                    id=row.id,
                    kind=ItemKind(row.kind),
                    text=row.text,
                    quote=row.quote,
                    segment_id=row.segment_id,
                    owner=row.owner,
                    due=row.due,
                    done=row.done,
                    start=start,
                )
                for row, start in s.execute(query)
            ]

    def mark_item(self, meeting_id: int, item_id: int, done: bool) -> bool:
        with self._new_session() as s:
            found = _changed(
                s, update(ItemRow).where(ItemRow.id == item_id, ItemRow.meeting_id == meeting_id).values(done=done)
            )
            s.commit()
            return found

    def speakers(self, meeting_id: int) -> list[Speaker]:
        query = select(SpeakerRow).where(SpeakerRow.meeting_id == meeting_id).order_by(SpeakerRow.number)
        with self._new_session() as s:
            return [row.to_domain() for row in s.scalars(query)]

    def name_speaker(self, meeting_id: int, number: int, name: str) -> bool:
        same = and_(SpeakerRow.meeting_id == meeting_id, SpeakerRow.number == number)
        with self._new_session() as s:
            found = _changed(s, update(SpeakerRow).where(same).values(name=name))
            s.commit()
            return found

    def segments_after(self, meeting_id: int, after_id: int, limit: int) -> list[Segment]:
        query = select(SegmentRow).where(SegmentRow.meeting_id == meeting_id, SegmentRow.id > after_id)
        with self._new_session() as s:
            return [row.to_domain() for row in s.scalars(query.order_by(SegmentRow.id).limit(limit))]

    def search(self, query: str, where: SearchFilter, limit: int) -> list[SearchHit]:
        with self._new_session() as s:
            found = (
                select(SegmentRow, MeetingRow)
                .join(MeetingRow, MeetingRow.id == SegmentRow.meeting_id)
                .where(_matches(query, s.get_bind().dialect.name))
            )
            found = found.where(*_within(where))
            rows = s.execute(found.order_by(SegmentRow.meeting_id.desc(), SegmentRow.start).limit(limit))
            return [SearchHit(row[0].to_domain(), row[1].to_domain()) for row in rows]

    def not_indexed(self, model: str) -> Meeting | None:
        pending = or_(MeetingRow.indexed_with.is_(None), MeetingRow.indexed_with != model)
        query = select(MeetingRow).where(MeetingRow.status == MeetingStatus.done, pending)
        with self._new_session() as s:
            row = s.scalars(query.order_by(MeetingRow.id.desc()).limit(1)).first()
            return row.to_domain() if row else None

    def save_passages(self, meeting_id: int, model: str, passages: Sequence[tuple[Passage, Sequence[float]]]) -> None:
        with self._new_session() as s:
            exists_still = _changed(s, update(MeetingRow).where(MeetingRow.id == meeting_id).values(indexed_with=model))
            if not exists_still:  # se borró mientras se preparaba
                return
            s.execute(delete(PassageRow).where(PassageRow.meeting_id == meeting_id))
            s.add_all(
                PassageRow(meeting_id=meeting_id, segment_id=p.segment_id, model=model, text=p.text, embedding=vector)
                for p, vector in passages
            )
            s.commit()

    def search_meaning(self, model: str, vector: Sequence[float], where: SearchFilter, limit: int) -> list[SearchHit]:
        with self._new_session() as s:
            query = (
                select(PassageRow.text, SegmentRow, MeetingRow)
                .join(SegmentRow, SegmentRow.id == PassageRow.segment_id)
                .join(MeetingRow, MeetingRow.id == PassageRow.meeting_id)
                .where(PassageRow.model == model, *_within(where))
                .order_by(distance(PassageRow.embedding, vector, s.get_bind().dialect.name), PassageRow.id)
                .limit(limit)
            )
            return [
                SearchHit(replace(segment.to_domain(), text=text), meeting.to_domain())
                for text, segment, meeting in s.execute(query)
            ]

    def questions(self, meeting_id: int) -> list[Question]:
        query = select(QuestionRow).where(QuestionRow.meeting_id == meeting_id).order_by(QuestionRow.id)
        with self._new_session() as s:
            return [row.to_domain() for row in s.scalars(query)]

    def save_question(self, meeting_id: int, question: Question) -> None:
        same = select(QuestionRow).where(QuestionRow.meeting_id == meeting_id, QuestionRow.key == question.key)
        with self._new_session() as s:
            row = s.scalars(same).first()
            if row is None:
                row = QuestionRow(meeting_id=meeting_id, key=question.key)
                s.add(row)
            row.text, row.ts, row.origin, row.answer = question.text, question.ts, question.origin, question.answer
            s.commit()

    def queue_length(self) -> int:
        with self._new_session() as s:
            return s.scalar(select(func.count()).select_from(ChunkRow).where(ChunkRow.status.in_(_OPEN))) or 0


class SqlJobs:
    """La cola: filas de `chunks` y `meetings` con arriendo. SKIP LOCKED deja convivir a varios workers en PostgreSQL
    (SQLite lo ignora, y tiene uno solo)."""

    def __init__(self, new_session: NewSession):
        self._new_session = new_session

    # ---------------------------------------------------------------- trozos
    def claim_chunk(self, now: datetime, abandoned_before: datetime, max_attempts: int) -> ChunkJob | None:
        waiting = and_(
            ChunkRow.status == ChunkStatus.pending,
            or_(ChunkRow.available_at.is_(None), ChunkRow.available_at <= now),
        )
        abandoned = and_(ChunkRow.status == ChunkStatus.processing, _abandoned(ChunkRow.claimed_at, abandoned_before))
        # Lo que se está grabando ahora va por delante de lo atrasado: alguien lo está leyendo en directo.
        live = case((MeetingRow.status == MeetingStatus.recording, 0), else_=1)
        query = (
            select(ChunkRow)
            .join(MeetingRow, MeetingRow.id == ChunkRow.meeting_id)
            .where(or_(waiting, abandoned))
            .order_by(live, ChunkRow.id)
            .limit(1)
            .with_for_update(skip_locked=True, of=ChunkRow)
        )
        with self._new_session() as s:
            while row := s.scalars(query).first():
                if row.attempts >= max_attempts:  # tumba al worker una y otra vez: no se insiste más
                    row.status = ChunkStatus.failed
                    row.error = "El proceso se interrumpió varias veces con este trozo"
                    s.commit()
                    continue
                owner = uuid.uuid4().hex
                row.status = ChunkStatus.processing
                row.attempts += 1
                row.claimed_at = now
                row.claimed_by = owner
                s.commit()
                return ChunkJob(row.to_domain(), owner)
        return None

    def _own_chunk(self, job: ChunkJob) -> Update:
        return update(ChunkRow).where(ChunkRow.id == job.chunk.id, ChunkRow.claimed_by == job.owner)

    def renew_chunk(self, job: ChunkJob, now: datetime) -> None:
        with self._new_session() as s:
            s.execute(self._own_chunk(job).values(claimed_at=now))
            s.commit()

    def complete_chunk(
        self, job: ChunkJob, segments: Sequence[NewSegment], now: datetime, speakers: Sequence[Speaker] = ()
    ) -> bool:
        with self._new_session() as s:
            done = self._own_chunk(job).values(status=ChunkStatus.done, processed_at=now, claimed_by=None, error=None)
            if not _changed(s, done):
                return False
            s.add_all(
                SegmentRow(
                    meeting_id=job.chunk.meeting_id,
                    chunk_id=job.chunk.id,
                    source=job.chunk.source,
                    start=n.start,
                    end=n.end,
                    text=n.text,
                    avg_logprob=n.avg_logprob,
                    no_speech_prob=n.no_speech_prob,
                    low_confidence=n.low_confidence,
                    speaker=n.speaker,
                )
                for n in segments
            )
            self._learn(s, job.chunk.meeting_id, speakers)
            s.commit()
            return True

    @staticmethod
    def _learn(s: Session, meeting_id: int, speakers: Sequence[Speaker]) -> None:
        """Guarda las huellas. Si otro worker dio de alta a la misma persona a la vez, el índice único hace fallar este
        trozo, que se repite ya conociéndola. El nombre no se toca: lo pone una persona."""
        rows = {r.number: r for r in s.scalars(select(SpeakerRow).where(SpeakerRow.meeting_id == meeting_id))}
        for speaker in speakers:
            row = rows.get(speaker.number)
            if row is None:
                row = SpeakerRow(meeting_id=meeting_id, number=speaker.number)
                s.add(row)
            row.voiceprint = json.dumps([round(x, 5) for x in speaker.voiceprint])

    def reject_chunk(self, job: ChunkJob, error: str, retry_at: datetime | None) -> None:
        with self._new_session() as s:
            s.execute(
                self._own_chunk(job).values(
                    status=ChunkStatus.pending if retry_at else ChunkStatus.failed,
                    available_at=retry_at,
                    claimed_by=None,
                    error=error,
                )
            )
            s.commit()

    def forget_audio(self, chunk_ids: Sequence[int]) -> None:
        with self._new_session() as s:
            s.execute(update(ChunkRow).where(ChunkRow.id.in_(chunk_ids)).values(path=None))
            s.commit()

    def audio_done_before(self, limit: datetime) -> list[Chunk]:
        query = select(ChunkRow).where(
            ChunkRow.status == ChunkStatus.done, ChunkRow.path.is_not(None), ChunkRow.processed_at < limit
        )
        with self._new_session() as s:
            return [row.to_domain() for row in s.scalars(query)]

    def close_transcribed(self) -> list[Meeting]:
        is_open = exists().where(ChunkRow.meeting_id == MeetingRow.id, ChunkRow.status.in_(_OPEN))
        with self._new_session() as s:
            rows = s.scalars(select(MeetingRow).where(MeetingRow.status == MeetingStatus.finished, ~is_open)).all()
            for row in rows:
                row.status = MeetingStatus.done
            closed = [row.id for row in rows]
            s.execute(update(SpeakerRow).where(SpeakerRow.meeting_id.in_(closed)).values(voiceprint=None))
            s.commit()
            return [row.to_domain() for row in rows]

    def retry_failed(self, meeting_id: int) -> int:
        with self._new_session() as s:
            chunks = s.scalars(
                select(ChunkRow).where(
                    ChunkRow.meeting_id == meeting_id, ChunkRow.status == ChunkStatus.failed, ChunkRow.path.is_not(None)
                )
            ).all()
            for c in chunks:
                c.status, c.attempts, c.available_at, c.error = ChunkStatus.pending, 0, None, None
            meeting = s.get(MeetingRow, meeting_id)
            if chunks and meeting and meeting.status == MeetingStatus.done:  # se reabre la transcripción
                meeting.status = MeetingStatus.finished
                self._request_summary(s, meeting_id)
            s.commit()
            return len(chunks)

    # ---------------------------------------------------------------- resúmenes
    def request_summary(self, meeting_id: int) -> None:
        with self._new_session() as s:
            self._request_summary(s, meeting_id)
            s.commit()

    @staticmethod
    def _request_summary(s: Session, meeting_id: int) -> None:
        s.execute(
            update(MeetingRow)
            .where(MeetingRow.id == meeting_id)
            .values(analysis_status=AnalysisStatus.pending, analysis_attempts=0, analysis_claimed_by=None)
        )

    def claim_summary(self, now: datetime, abandoned_before: datetime, max_attempts: int) -> SummaryJob | None:
        running = MeetingRow.analysis_status == AnalysisStatus.running
        abandoned = and_(running, _abandoned(MeetingRow.analysis_claimed_at, abandoned_before))
        query = (
            select(MeetingRow)
            .where(
                MeetingRow.status == MeetingStatus.done,
                or_(MeetingRow.analysis_status == AnalysisStatus.pending, abandoned),
            )
            .order_by(MeetingRow.id)
            .limit(1)
        )
        with self._new_session() as s:
            while row := s.scalars(query.with_for_update(skip_locked=True)).first():
                if row.analysis_attempts >= max_attempts:
                    row.analysis_status = AnalysisStatus.failed
                    row.analysis_error = "El resumen se interrumpió varias veces"
                    s.commit()
                    continue
                owner = uuid.uuid4().hex
                row.analysis_status = AnalysisStatus.running
                row.analysis_attempts += 1
                row.analysis_claimed_at = now
                row.analysis_claimed_by = owner
                s.commit()
                return SummaryJob(row.to_domain(), owner)
        return None

    def _own_summary(self, job: SummaryJob) -> Update:
        return update(MeetingRow).where(MeetingRow.id == job.meeting.id, MeetingRow.analysis_claimed_by == job.owner)

    def renew_summary(self, job: SummaryJob, now: datetime) -> None:
        with self._new_session() as s:
            s.execute(self._own_summary(job).values(analysis_claimed_at=now))
            s.commit()

    def complete_summary(
        self,
        job: SummaryJob,
        status: AnalysisStatus,
        summary: str | None = None,
        error: str | None = None,
        items: Sequence[NewItem] = (),
    ) -> Meeting | None:
        values: dict[str, Any] = {"analysis_status": status, "analysis_error": error, "analysis_claimed_by": None}
        if status == AnalysisStatus.done:  # si falla, se conserva el resumen anterior
            values["summary"] = summary
        with self._new_session() as s:
            if not _changed(s, self._own_summary(job).values(values)):
                return None
            if status == AnalysisStatus.done:
                self._replace_items(s, job.meeting.id, items)
            s.commit()
            row = s.get(MeetingRow, job.meeting.id)
            return row.to_domain() if row else None

    @staticmethod
    def _replace_items(s: Session, meeting_id: int, items: Sequence[NewItem]) -> None:
        """Al resumir otra vez, lo que ya estaba hecho sigue hecho."""
        before = s.scalars(select(ItemRow).where(ItemRow.meeting_id == meeting_id)).all()
        done = {(row.kind, fold(row.text)) for row in before if row.done}
        s.execute(delete(ItemRow).where(ItemRow.meeting_id == meeting_id))
        s.add_all(
            ItemRow(
                meeting_id=meeting_id,
                segment_id=i.segment_id,
                kind=i.kind,
                text=i.text,
                quote=i.quote,
                owner=i.owner,
                due=i.due,
                done=(i.kind, fold(i.text)) in done,
            )
            for i in items
        )


class SqlAudit:
    def __init__(self, new_session: NewSession):
        self._new_session = new_session

    def record(self, method: str, path: str, status: int, client: str) -> None:
        with self._new_session() as s:
            s.add(AuditRow(method=method, path=path[:300], status=status, client=client))
            s.commit()
