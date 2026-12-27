"""Dependencias ya cableadas que reciben los casos de uso. Lo construye `transcriber.bootstrap`.

El transcriptor y el analizador son funciones: se crean solo cuando hacen falta
(cargar Whisper es caro y la API no lo necesita).
"""

from collections.abc import Callable
from dataclasses import dataclass

from transcriber.application.ports import (
    AnalyzerPort,
    AudioStorePort,
    AuditPort,
    DiarizerPort,
    EmbedderPort,
    JobQueue,
    LlmStatus,
    MeetingRepository,
    TranscriberPort,
)


@dataclass
class Runtime:
    init_db: Callable[[], None]
    meetings: MeetingRepository
    jobs: JobQueue
    audit: AuditPort
    audio: AudioStorePort
    transcriber: Callable[[], TranscriberPort]
    diarizer: Callable[[], DiarizerPort | None]
    analyzer: Callable[[], AnalyzerPort | None]
    embedder: Callable[[], EmbedderPort | None]
    llm_status: Callable[[], LlmStatus]
    index_paused_until: float = 0.0
