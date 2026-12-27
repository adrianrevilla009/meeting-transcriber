from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

# Valor centinela: no es una credencial, marca que MT_API_TOKEN no está configurado.
UNSET_TOKEN = "change-me"  # noqa: S105  # nosec B105


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="MT_", env_file=".env", extra="ignore")

    database_url: str = "sqlite:///./data/mt.db"
    audio_dir: Path = Path("./data/audio")
    export_dir: Path = Path("./data/exports")

    # Seguridad: token simple para API y agente.
    api_token: str = UNSET_TOKEN  # sin MT_API_TOKEN la API rechaza todas las peticiones

    # Transcripción
    transcriber: str = "faster-whisper"  # "faster-whisper" | "fake"
    whisper_model: str = "small"  # small/medium/turbo en CPU; large-v3 si hay GPU
    whisper_device: str = "cpu"
    whisper_compute_type: str = "int8"
    whisper_beam_size: int = 5  # más alto = algo más preciso y más lento (1 = voraz)
    whisper_threads: int = 0  # núcleos por transcripción (0 = los que elija la biblioteca)
    whisper_batch_size: int = 0  # trozos de voz a la vez: más rápido con más memoria (0 = de uno en uno)
    whisper_language: str = "es"
    whisper_models_dir: Path = Path("./data/models")
    glossary: str = ""  # términos separados por coma; va al initial_prompt

    speakers: bool = True  # distinguir quién habla en el audio del ordenador (modelos: make models)

    # Umbrales de fiabilidad: por debajo se marca el segmento con [?]
    min_avg_logprob: float = -0.8
    max_no_speech_prob: float = 0.6

    # Retención del audio tras transcribir: 0 = borrar al instante
    audio_retention_days: int = 0

    worker_poll_seconds: float = 2.0
    worker_lease_seconds: float = 120.0  # sin latido durante este tiempo, el trabajo se da por abandonado
    max_attempts: int = 3  # intentos por trozo antes de darlo por fallido
    retry_seconds: float = 15.0  # espera antes de reintentar un trozo (se multiplica por el nº de intento)

    # Análisis con LLM local (Ollama). "none" desactiva el análisis.
    analyzer: str = "ollama"  # "ollama" | "fake" | "none"
    ollama_url: str = "http://localhost:11434"
    ollama_model: str = "qwen2.5:7b"
    ollama_timeout: float = 900.0
    ollama_num_ctx: int = 8192  # ventana de contexto del LLM; el valor por defecto de Ollama (2-4k) recorta
    # Buscar por significado, también con Ollama. Vacío lo desactiva.
    embedding_model: str = "embeddinggemma"
    analysis_window_chars: int = 6000


@lru_cache
def get_settings() -> Settings:
    return Settings()
