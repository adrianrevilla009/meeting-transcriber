"""El adaptador de faster-whisper, con la biblioteca sustituida: el modelo real pesa cientos de MB."""

import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from bench.whisper import word_error_rate

from transcriber.adapters.outbound.transcription.faster_whisper import FasterWhisperTranscriber
from transcriber.config import Settings


@pytest.fixture
def library(monkeypatch):
    calls = SimpleNamespace(model=None, single=None, batched=None)
    heard = [SimpleNamespace(start=0, end=1, text=t, avg_logprob=-0.1, no_speech_prob=0.0) for t in (" hola ", "  ")]

    class WhisperModel:
        def __init__(self, name, **options):
            calls.model = (name, options)

        def transcribe(self, path, **options):
            calls.single = options
            return iter(heard), None

    class BatchedInferencePipeline:
        def __init__(self, model):
            pass

        def transcribe(self, path, **options):
            calls.batched = options
            return iter(heard), None

    module = SimpleNamespace(WhisperModel=WhisperModel, BatchedInferencePipeline=BatchedInferencePipeline)
    monkeypatch.setitem(sys.modules, "faster_whisper", module)
    return calls


def test_transcribes_locally_and_drops_empty_lines(library, tmp_path):
    whisper = FasterWhisperTranscriber(Settings(whisper_models_dir=tmp_path / "models", glossary="Bizum"))
    assert [s.text for s in whisper.transcribe(Path("a.wav"))] == ["hola"]
    assert library.model[1]["local_files_only"] is True  # nunca descarga nada mientras transcribe
    assert "Bizum" in library.single["initial_prompt"] and library.single["vad_filter"]
    assert library.batched is None


def test_can_transcribe_in_batches(library, tmp_path):
    settings = Settings(whisper_models_dir=tmp_path, whisper_batch_size=8, whisper_threads=4)
    assert [s.text for s in FasterWhisperTranscriber(settings).transcribe(Path("a.wav"))] == ["hola"]
    assert library.batched["batch_size"] == 8 and library.single is None
    assert library.model[1]["cpu_threads"] == 4


def test_word_error_rate_counts_changed_missing_and_extra_words():
    said = ["la", "entrega", "es", "el", "jueves"]
    assert word_error_rate(said, said) == 0
    assert word_error_rate(said, ["la", "entrega", "el", "viernes", "jueves"]) == pytest.approx(2 / 5)
    assert word_error_rate(said, []) == 1
