from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from transcriber.domain.models import AnalysisStatus, ChunkStatus, MeetingStatus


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
    analysis_error: str | None = None
    summary: str | None = None
    created_at: datetime
    finished_at: datetime | None = None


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
    source: str
    status: ChunkStatus


class SegmentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    source: str
    start: float
    end: float
    text: str
    avg_logprob: float | None
    low_confidence: bool


class SearchHit(BaseModel):
    meeting_id: int
    segment_id: int
    start: float
    text: str
