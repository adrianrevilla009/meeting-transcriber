"""Tablas (SQLAlchemy) y su paso a objetos del dominio. Fuera de la persistencia nadie las conoce."""

import json
from collections.abc import Sequence
from datetime import UTC, datetime

from sqlalchemy import DateTime, Enum, Float, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from transcriber.adapters.outbound.persistence.vectors import Vector
from transcriber.domain.models import (
    AnalysisStatus,
    Chunk,
    ChunkStatus,
    Meeting,
    MeetingStatus,
    Question,
    QuestionOrigin,
    Segment,
    utcnow,
)
from transcriber.domain.speakers import Speaker


class Base(DeclarativeBase):
    pass


def as_utc(at: datetime) -> datetime:
    """SQLite devuelve las fechas sin zona; siempre se guardan en UTC."""
    return at if at.tzinfo else at.replace(tzinfo=UTC)


class MeetingRow(Base):
    __tablename__ = "meetings"

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(200), default="")
    project: Mapped[str] = mapped_column(String(100), default="")
    status: Mapped[MeetingStatus] = mapped_column(Enum(MeetingStatus), default=MeetingStatus.recording)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    analysis_status: Mapped[str] = mapped_column(String(20), default="pending")  # pending|running|done|failed|skipped
    analysis_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    analysis_attempts: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    analysis_claimed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    analysis_claimed_by: Mapped[str | None] = mapped_column(String(32), nullable=True)
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    indexed_with: Mapped[str | None] = mapped_column(String(100), nullable=True)  # modelo de sus `passages`

    def to_domain(self) -> Meeting:
        return Meeting(
            id=self.id,
            title=self.title,
            project=self.project,
            status=self.status,
            created_at=as_utc(self.created_at),
            finished_at=as_utc(self.finished_at) if self.finished_at else None,
            analysis_status=AnalysisStatus(self.analysis_status),
            analysis_error=self.analysis_error,
            summary=self.summary,
        )


class ChunkRow(Base):
    """Trozo de audio subido por el agente. El audio se borra tras transcribir."""

    __tablename__ = "chunks"
    # Subir dos veces el mismo trozo (un reintento tras un corte) no debe duplicarlo.
    __table_args__ = (Index("uq_chunks_meeting_source_seq", "meeting_id", "source", "seq", unique=True),)

    id: Mapped[int] = mapped_column(primary_key=True)
    meeting_id: Mapped[int] = mapped_column(ForeignKey("meetings.id", ondelete="CASCADE"), index=True)
    seq: Mapped[int] = mapped_column(Integer)
    source: Mapped[str] = mapped_column(String(20), default="mix")  # mic | system | mix
    offset_seconds: Mapped[float] = mapped_column(Float, default=0.0)  # inicio dentro de la reunión
    path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    status: Mapped[ChunkStatus] = mapped_column(Enum(ChunkStatus), default=ChunkStatus.pending, index=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Arriendo: quién lo procesa y su último latido. Si el worker muere, otro lo recoge al caducar.
    attempts: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    available_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    claimed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    claimed_by: Mapped[str | None] = mapped_column(String(32), nullable=True)

    def to_domain(self) -> Chunk:
        return Chunk(
            id=self.id,
            meeting_id=self.meeting_id,
            seq=self.seq,
            source=self.source,
            offset_seconds=self.offset_seconds,
            status=self.status,
            path=self.path,
            attempts=self.attempts,
            error=self.error,
        )


class SegmentRow(Base):
    """`text` es lo que se enseña y se busca; `original_text` guarda lo que escribió Whisper si alguien lo corrigió."""

    __tablename__ = "segments"

    id: Mapped[int] = mapped_column(primary_key=True)
    meeting_id: Mapped[int] = mapped_column(ForeignKey("meetings.id", ondelete="CASCADE"), index=True)
    chunk_id: Mapped[int | None] = mapped_column(ForeignKey("chunks.id", ondelete="SET NULL"), nullable=True)
    source: Mapped[str] = mapped_column(String(20), default="mix")
    start: Mapped[float] = mapped_column(Float)  # segundos desde el inicio de la reunión
    end: Mapped[float] = mapped_column(Float)
    text: Mapped[str] = mapped_column(Text)
    avg_logprob: Mapped[float | None] = mapped_column(Float, nullable=True)
    no_speech_prob: Mapped[float | None] = mapped_column(Float, nullable=True)
    low_confidence: Mapped[bool] = mapped_column(default=False)
    original_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    speaker: Mapped[int | None] = mapped_column(Integer, nullable=True)  # speakers.number

    def to_domain(self) -> Segment:
        return Segment(
            id=self.id,
            meeting_id=self.meeting_id,
            source=self.source,
            start=self.start,
            end=self.end,
            text=self.text,
            avg_logprob=self.avg_logprob,
            no_speech_prob=self.no_speech_prob,
            low_confidence=self.low_confidence,
            original_text=self.original_text,
            speaker=self.speaker,
        )


class SpeakerRow(Base):
    """Una voz distinta de la reunión. La huella solo hace falta para reconocerla mientras se transcribe: al acabar se
    borra (ADR 0008)."""

    __tablename__ = "speakers"
    __table_args__ = (Index("uq_speakers_meeting_number", "meeting_id", "number", unique=True),)

    id: Mapped[int] = mapped_column(primary_key=True)
    meeting_id: Mapped[int] = mapped_column(ForeignKey("meetings.id", ondelete="CASCADE"))
    number: Mapped[int] = mapped_column(Integer)
    name: Mapped[str] = mapped_column(String(100), default="", server_default="")
    voiceprint: Mapped[str | None] = mapped_column(Text, nullable=True)  # JSON

    def to_domain(self) -> Speaker:
        return Speaker(self.number, self.name, tuple(json.loads(self.voiceprint)) if self.voiceprint else ())


class ItemRow(Base):
    __tablename__ = "items"

    id: Mapped[int] = mapped_column(primary_key=True)
    meeting_id: Mapped[int] = mapped_column(ForeignKey("meetings.id", ondelete="CASCADE"), index=True)
    segment_id: Mapped[int] = mapped_column(ForeignKey("segments.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(20))
    text: Mapped[str] = mapped_column(Text)
    quote: Mapped[str] = mapped_column(Text)
    owner: Mapped[str | None] = mapped_column(String(100), nullable=True)
    due: Mapped[str | None] = mapped_column(String(100), nullable=True)
    done: Mapped[bool] = mapped_column(default=False)


class QuestionRow(Base):
    __tablename__ = "questions"
    __table_args__ = (Index("uq_questions_meeting_key", "meeting_id", "key", unique=True),)

    id: Mapped[int] = mapped_column(primary_key=True)
    meeting_id: Mapped[int] = mapped_column(ForeignKey("meetings.id", ondelete="CASCADE"))
    key: Mapped[str] = mapped_column(String(40))
    text: Mapped[str] = mapped_column(Text)
    ts: Mapped[float] = mapped_column(Float)
    origin: Mapped[str] = mapped_column(String(20))
    answer: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    def to_domain(self) -> Question:
        return Question(
            key=self.key, text=self.text, ts=self.ts, origin=QuestionOrigin(self.origin), answer=self.answer
        )


class PassageRow(Base):
    """Varias frases seguidas y su vector, para buscar por significado. Se puede borrar y rehacer sin perder nada."""

    __tablename__ = "passages"

    id: Mapped[int] = mapped_column(primary_key=True)
    meeting_id: Mapped[int] = mapped_column(ForeignKey("meetings.id", ondelete="CASCADE"), index=True)
    segment_id: Mapped[int] = mapped_column(ForeignKey("segments.id", ondelete="CASCADE"))
    model: Mapped[str] = mapped_column(String(100))
    text: Mapped[str] = mapped_column(Text)
    embedding: Mapped[Sequence[float]] = mapped_column(Vector())


class AuditRow(Base):
    __tablename__ = "audit_log"

    id: Mapped[int] = mapped_column(primary_key=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    method: Mapped[str] = mapped_column(String(10))
    path: Mapped[str] = mapped_column(String(300))
    status: Mapped[int] = mapped_column(Integer)
    client: Mapped[str] = mapped_column(String(100), default="")
