from datetime import datetime
from typing import Annotated, Literal, cast

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from transcriber.domain.models import AnalysisStatus, ChunkStatus, ItemKind, MeetingStatus, QuestionOrigin, SearchHit

Source = Literal["mic", "system", "mix"]


class MeetingCreate(BaseModel):
    title: str = Field(default="", max_length=200)
    project: str = Field(default="", max_length=100)


class MeetingChange(BaseModel):
    """Lo que no se envía no cambia."""

    title: str | None = Field(default=None, max_length=200)
    project: str | None = Field(default=None, max_length=100)


class MeetingItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    project: str
    status: MeetingStatus
    analysis_status: AnalysisStatus
    created_at: datetime
    finished_at: datetime | None


class MeetingOut(MeetingItem):
    analysis_error: str | None
    summary: str | None


class MeetingProgress(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    chunks_total: int
    chunks_pending: int
    chunks_processing: int
    chunks_done: int
    chunks_failed: int
    segments: int


class SystemInfo(BaseModel):
    whisper_model: str
    whisper_language: str
    analyzer: str
    ollama_model: str
    ollama_reachable: bool
    ollama_model_installed: bool
    queue: int


class ChunkOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    meeting_id: int
    seq: int
    source: Source
    status: ChunkStatus


class SegmentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    source: Source
    start: float
    end: float
    text: str
    low_confidence: bool
    # Lo que no se sabe se omite al listar: son miles de líneas y casi nunca llevan los tres.
    avg_logprob: float | None = None
    speaker: int | None = None  # `number` en /speakers; falta si no se distinguió
    original_text: str | None = None  # lo que escribió Whisper, si la frase se ha corregido


class SpeakerOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    number: int
    name: str


class SpeakerName(BaseModel):
    name: str = Field(max_length=100)


class Correction(BaseModel):
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=5000)] | None = Field(
        description="El texto corregido, o `null` para volver al original"
    )


class ItemOut(BaseModel):
    """Tarea, decisión o fecha. `quote` se dijo literalmente en `segment_id`."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    kind: ItemKind
    text: str
    owner: str | None
    due: str | None
    done: bool
    quote: str
    segment_id: int
    start: float


class ItemChange(BaseModel):
    done: bool


class QuestionIn(BaseModel):
    text: str = Field(min_length=1, max_length=2000)
    ts: float = Field(ge=0)
    origin: QuestionOrigin
    answer: str | None = Field(default=None, max_length=20_000)


class QuestionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    key: str
    text: str
    ts: float
    origin: QuestionOrigin
    answer: str | None


class SearchHitOut(BaseModel):
    meeting_id: int
    meeting_title: str
    meeting_date: datetime
    project: str
    segment_id: int
    source: Source
    start: float
    text: str

    @classmethod
    def of(cls, hit: SearchHit) -> "SearchHitOut":
        return cls(
            meeting_id=hit.meeting.id,
            meeting_title=hit.meeting.title,
            meeting_date=hit.meeting.created_at,
            project=hit.meeting.project,
            segment_id=hit.segment.id,
            source=cast(Source, hit.segment.source),
            start=hit.segment.start,
            text=hit.segment.text,
        )
