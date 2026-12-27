"""Puertos: lo que el núcleo necesita del mundo exterior. Los adaptadores los implementan."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Protocol

from transcriber.domain.items import RawItem
from transcriber.domain.models import (
    AnalysisStatus,
    Chunk,
    Item,
    Meeting,
    NewItem,
    NewSegment,
    Progress,
    Question,
    SearchFilter,
    SearchHit,
    Segment,
)
from transcriber.domain.passages import Passage
from transcriber.domain.speakers import Speaker, Voice
from transcriber.domain.transcription import RawSegment


class TranscriberPort(Protocol):
    def transcribe(self, path: Path) -> list[RawSegment]: ...


class DiarizerPort(Protocol):
    def voices(self, path: Path) -> list[Voice]:
        """Las voces distintas que se oyen en ese audio."""
        ...


class AnalyzerPort(Protocol):
    def summarize(self, transcript_window: str) -> str: ...

    def merge(self, partial_summaries: list[str]) -> str: ...

    def extract(self, transcript_window: str) -> list[RawItem]:
        """Tareas, decisiones y fechas que dice haber encontrado. Nadie las ha comprobado todavía."""
        ...


class EmbedderUnavailable(Exception):
    """No se puede calcular el significado: el modelo no está o no responde. El mensaje dice qué hacer."""


class EmbedderPort(Protocol):
    """Convierte texto en vectores: cuanto más parecido el significado, más cerca."""

    model: str

    def documents(self, texts: Sequence[str]) -> list[list[float]]: ...

    def query(self, text: str) -> list[float]: ...


class AudioStorePort(Protocol):
    def path_for(self, meeting_id: int, seq: int, source: str, suffix: str) -> Path: ...

    def delete(self, path: str | None) -> None: ...


@dataclass(frozen=True)
class LlmStatus:
    reachable: bool
    model_installed: bool


class MeetingRepository(Protocol):
    """Reuniones y su transcripción. Cada método es una operación completa (su propia transacción)."""

    def create(self, title: str, project: str) -> Meeting: ...

    def get(self, meeting_id: int) -> Meeting | None: ...

    def list_all(self, project: str | None = None) -> list[Meeting]: ...

    def progress(self, meeting_id: int) -> Progress: ...

    def rename(self, meeting_id: int, title: str, project: str) -> None: ...

    def finish(self, meeting_id: int, at: datetime) -> None:
        """Marca el fin de la grabación. Repetirlo no cambia nada."""

    def delete(self, meeting_id: int) -> list[str]:
        """Borra la reunión entera y devuelve los archivos de audio que quedaban."""
        ...

    def find_chunk(self, meeting_id: int, source: str, seq: int) -> Chunk | None: ...

    def add_chunk(self, meeting_id: int, source: str, seq: int, offset_seconds: float, path: str) -> Chunk:
        """Da de alta un trozo. Si a la vez llegó otra copia, devuelve la que ganó."""
        ...

    def transcript(self, meeting_id: int) -> list[Segment]:
        """Toda la transcripción, por orden de tiempo."""
        ...

    def correct(self, meeting_id: int, segment_id: int, text: str | None) -> Segment | None:
        """Cambia lo que se enseña de una frase y conserva el original. `None` lo restaura."""
        ...

    def items(self, meeting_id: int) -> list[Item]:
        """Tareas, decisiones y fechas, en el orden en que se dijeron."""
        ...

    def mark_item(self, meeting_id: int, item_id: int, done: bool) -> bool:
        """False si ese punto no es de la reunión."""
        ...

    def speakers(self, meeting_id: int) -> list[Speaker]:
        """Las voces distintas de la reunión, por orden de aparición."""
        ...

    def name_speaker(self, meeting_id: int, number: int, name: str) -> bool:
        """False si esa persona no está en la reunión."""
        ...

    def segments_after(self, meeting_id: int, after_id: int, limit: int) -> list[Segment]:
        """Lo que se ha añadido después de `after_id`, por orden de llegada."""
        ...

    def search(self, query: str, where: SearchFilter, limit: int) -> list[SearchHit]:
        """Frases con esas palabras (en cualquier orden y forma) o con ese fragmento tal cual, sin mirar las tildes.
        Primero las reuniones más recientes."""
        ...

    def not_indexed(self, model: str) -> Meeting | None:
        """Una reunión transcrita que ese modelo aún no ha preparado para buscar por significado."""
        ...

    def save_passages(self, meeting_id: int, model: str, passages: Sequence[tuple[Passage, Sequence[float]]]) -> None:
        """Sustituye los trozos de la reunión."""

    def search_meaning(self, model: str, vector: Sequence[float], where: SearchFilter, limit: int) -> list[SearchHit]:
        """Los trozos de conversación más parecidos, del más al menos."""
        ...

    def questions(self, meeting_id: int) -> list[Question]:
        """Preguntas al asistente, en el orden en que se hicieron."""
        ...

    def save_question(self, meeting_id: int, question: Question) -> None:
        """La crea o la sustituye (misma `key`)."""

    def queue_length(self) -> int:
        """Trozos por transcribir, de todas las reuniones."""
        ...


@dataclass(frozen=True)
class ChunkJob:
    chunk: Chunk
    owner: str  # quien tiene el arriendo; sin él no se guarda nada


@dataclass(frozen=True)
class SummaryJob:
    meeting: Meeting
    owner: str


class JobQueue(Protocol):
    """La cola de trabajo. Coger un trabajo es arrendarlo: si nadie lo renueva, otro puede cogerlo (ADR 0003)."""

    def claim_chunk(self, now: datetime, abandoned_before: datetime, max_attempts: int) -> ChunkJob | None: ...

    def renew_chunk(self, job: ChunkJob, now: datetime) -> None: ...

    def complete_chunk(
        self, job: ChunkJob, segments: Sequence[NewSegment], now: datetime, speakers: Sequence[Speaker] = ()
    ) -> bool:
        """Guarda la transcripción del trozo y las voces oídas. False si el arriendo ya era de otro: entonces no guarda
        nada."""
        ...

    def reject_chunk(self, job: ChunkJob, error: str, retry_at: datetime | None) -> None:
        """Devuelve el trozo a la cola para `retry_at`, o lo da por fallido si no hay más intentos."""

    def forget_audio(self, chunk_ids: Sequence[int]) -> None: ...

    def audio_done_before(self, limit: datetime) -> list[Chunk]:
        """Trozos transcritos antes de esa fecha que aún conservan su audio."""
        ...

    def close_transcribed(self) -> list[Meeting]:
        """Da por transcritas las reuniones terminadas a las que no les queda ningún trozo."""
        ...

    def retry_failed(self, meeting_id: int) -> int:
        """Vuelve a encolar los trozos fallidos que conservan su audio. Devuelve cuántos."""
        ...

    def request_summary(self, meeting_id: int) -> None:
        """Pide un resumen nuevo. Si había uno en marcha pierde el arriendo y su resultado se descarta."""

    def claim_summary(self, now: datetime, abandoned_before: datetime, max_attempts: int) -> SummaryJob | None: ...

    def renew_summary(self, job: SummaryJob, now: datetime) -> None: ...

    def complete_summary(
        self,
        job: SummaryJob,
        status: AnalysisStatus,
        summary: str | None = None,
        error: str | None = None,
        items: Sequence[NewItem] = (),
    ) -> Meeting | None:
        """Guarda el resultado (los puntos nuevos sustituyen a los anteriores) y devuelve la reunión, o None si el
        arriendo ya no valía."""
        ...


class AuditPort(Protocol):
    def record(self, method: str, path: str, status: int, client: str) -> None: ...
