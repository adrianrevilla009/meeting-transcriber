from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from transcriber.domain.models import AnalysisStatus, ChunkStatus, MeetingStatus, QuestionOrigin

Source = Literal["mic", "system", "mix"]


class MeetingCreate(BaseModel):
    title: str = Field(default="", max_length=200)
    project: str = Field(default="", max_length=100)


class MeetingOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    project: str
    status: MeetingStatus
    analysis_status: AnalysisStatus
    analysis_error: str | None
    summary: str | None
    created_at: datetime
    finished_at: datetime | None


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
    avg_logprob: float | None
    low_confidence: bool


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


class SearchHit(BaseModel):
    meeting_id: int
    segment_id: int
    start: float
    text: str
