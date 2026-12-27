"""Entidades. No saben cómo se guardan ni quién las pide."""

import enum
from dataclasses import dataclass
from datetime import UTC, datetime

LABELS = {"mic": "Yo", "system": "Otros"}  # quién habla en cada fuente de audio


def utcnow() -> datetime:
    return datetime.now(UTC)


class MeetingStatus(enum.StrEnum):
    recording = "recording"
    finished = "finished"  # se avisó del fin; quedan trozos por procesar
    done = "done"  # todos los trozos transcritos


class ChunkStatus(enum.StrEnum):
    pending = "pending"
    processing = "processing"
    done = "done"
    failed = "failed"


class AnalysisStatus(enum.StrEnum):
    pending = "pending"
    running = "running"
    done = "done"
    failed = "failed"
    skipped = "skipped"  # sin LLM configurado


@dataclass(frozen=True)
class Meeting:
    id: int
    title: str
    project: str
    status: MeetingStatus
    created_at: datetime
    finished_at: datetime | None = None
    analysis_status: AnalysisStatus = AnalysisStatus.pending
    analysis_error: str | None = None
    summary: str | None = None


@dataclass(frozen=True)
class Chunk:
    """Trozo de audio subido por el navegador o el agente. El audio se borra tras transcribir (`path` queda vacío)."""

    id: int
    meeting_id: int
    seq: int
    source: str
    offset_seconds: float  # inicio dentro de la reunión
    status: ChunkStatus
    path: str | None = None
    attempts: int = 0
    error: str | None = None


@dataclass(frozen=True)
class Segment:
    """Una línea de la transcripción. Lo que escribió Whisper no se pierde nunca: si alguien corrige la frase, queda en
    `original_text`."""

    id: int
    meeting_id: int
    source: str
    start: float  # segundos desde el inicio de la reunión
    end: float
    text: str
    avg_logprob: float | None = None
    no_speech_prob: float | None = None
    low_confidence: bool = False
    original_text: str | None = None  # solo si se ha corregido
    speaker: int | None = None  # qué voz de la reunión la dijo, si se pudo distinguir


@dataclass(frozen=True)
class NewSegment:
    """Una línea recién transcrita, aún sin guardar."""

    start: float
    end: float
    text: str
    avg_logprob: float | None
    no_speech_prob: float | None
    low_confidence: bool
    speaker: int | None = None


class QuestionOrigin(enum.StrEnum):
    detected = "detected"  # la detectó el asistente en la conversación
    manual = "manual"  # la escribió quien usa la herramienta


@dataclass(frozen=True)
class Question:
    """Pregunta al asistente en vivo, con su respuesta si la tuvo."""

    key: str  # la identifica dentro de la reunión; la pone el asistente
    text: str
    ts: float  # segundos desde el inicio de la reunión
    origin: QuestionOrigin
    answer: str | None = None


class ItemKind(enum.StrEnum):
    task = "task"
    decision = "decision"
    date = "date"


@dataclass(frozen=True)
class NewItem:
    """Tarea, decisión o fecha sacada de la reunión. `quote` está literalmente en la transcripción, en `segment_id`."""

    kind: ItemKind
    text: str
    quote: str
    segment_id: int
    owner: str | None = None  # quién se encarga
    due: str | None = None  # para cuándo, con las palabras que se usaron


@dataclass(frozen=True)
class Item(NewItem):
    id: int = 0
    start: float = 0.0  # cuándo se dijo
    done: bool = False


@dataclass(frozen=True)
class SearchHit:
    """Una frase encontrada, con lo necesario para saber de qué reunión es."""

    segment: Segment
    meeting: Meeting


@dataclass(frozen=True)
class SearchFilter:
    project: str | None = None
    since: datetime | None = None  # reuniones empezadas a partir de aquí
    until: datetime | None = None  # y antes de aquí


@dataclass(frozen=True)
class Progress:
    chunks_pending: int
    chunks_processing: int
    chunks_done: int
    chunks_failed: int
    segments: int

    @property
    def chunks_total(self) -> int:
        return self.chunks_pending + self.chunks_processing + self.chunks_done + self.chunks_failed
