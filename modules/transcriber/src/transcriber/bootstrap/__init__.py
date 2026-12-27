"""Raíz de composición: el ÚNICO sitio que conoce los adaptadores concretos y los cablea.

Cambiar de proveedor (otro LLM, otro transcriptor, otro almacén) = escribir un adaptador y tocar aquí.
"""

import logging

from transcriber.adapters.outbound.analysis.fake import FakeAnalyzer
from transcriber.adapters.outbound.analysis.ollama import OllamaAnalyzer, ollama_status
from transcriber.adapters.outbound.diarization import sherpa
from transcriber.adapters.outbound.diarization.fake import FakeDiarizer
from transcriber.adapters.outbound.embedding.fake import FakeEmbedder
from transcriber.adapters.outbound.embedding.ollama import OllamaEmbedder
from transcriber.adapters.outbound.persistence import database
from transcriber.adapters.outbound.persistence.repositories import SqlAudit, SqlJobs, SqlMeetings
from transcriber.adapters.outbound.storage.audio_fs import FsAudioStore
from transcriber.adapters.outbound.transcription.fake import FakeTranscriber
from transcriber.adapters.outbound.transcription.faster_whisper import FasterWhisperTranscriber
from transcriber.application.ports import AnalyzerPort, DiarizerPort, EmbedderPort, LlmStatus, TranscriberPort
from transcriber.application.runtime import Runtime
from transcriber.config import get_settings

_transcriber: TranscriberPort | None = None
_diarizer: DiarizerPort | None = None
_runtime: Runtime | None = None
log = logging.getLogger("bootstrap")


def get_transcriber() -> TranscriberPort:
    """Una sola instancia: cargar el modelo Whisper es caro."""
    global _transcriber
    if _transcriber is None:
        s = get_settings()
        _transcriber = FakeTranscriber() if s.transcriber == "fake" else FasterWhisperTranscriber(s)
    return _transcriber


def get_diarizer() -> DiarizerPort | None:
    global _diarizer
    s = get_settings()
    if not s.speakers:
        return None
    if _diarizer is None:
        if s.transcriber == "fake":
            _diarizer = FakeDiarizer()
        elif sherpa.installed(s.whisper_models_dir):
            _diarizer = sherpa.SherpaDiarizer(s.whisper_models_dir)
        else:
            log.warning("Faltan los modelos para distinguir quién habla: se descargan con «make models»")
    return _diarizer


def get_analyzer() -> AnalyzerPort | None:
    name = get_settings().analyzer
    if name == "ollama":
        return OllamaAnalyzer()
    if name == "fake":
        return FakeAnalyzer()
    return None


def get_embedder() -> EmbedderPort | None:
    s = get_settings()
    if s.analyzer == "fake":
        return FakeEmbedder()
    return OllamaEmbedder() if s.analyzer == "ollama" and s.embedding_model else None


def get_llm_status() -> LlmStatus:
    if get_settings().analyzer == "ollama":
        return ollama_status()
    return LlmStatus(reachable=False, model_installed=False)


def get_runtime() -> Runtime:
    global _runtime
    if _runtime is None:
        _runtime = Runtime(
            init_db=database.init_db,
            meetings=SqlMeetings(database.new_session),
            jobs=SqlJobs(database.new_session),
            audit=SqlAudit(database.new_session),
            audio=FsAudioStore(),
            transcriber=get_transcriber,
            diarizer=get_diarizer,
            analyzer=get_analyzer,
            embedder=get_embedder,
            llm_status=get_llm_status,
        )
    return _runtime


def reset() -> None:
    """Solo para tests: descarta instancias en caché."""
    global _transcriber, _diarizer, _runtime
    _transcriber = None
    _diarizer = None
    _runtime = None
    database.reset_engine()
