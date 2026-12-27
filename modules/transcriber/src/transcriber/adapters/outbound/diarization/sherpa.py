"""Adaptador para distinguir voces en local y sin GPU: sherpa-onnx, con dos modelos abiertos que no piden cuenta.

- Turnos: pyannote segmentation 3.0 (MIT).
- Huella de voz: WeSpeaker ResNet34 entrenado con VoxCeleb (CC-BY 4.0).
"""

import hashlib
import io
import tarfile
from pathlib import Path
from typing import Any

import httpx

from transcriber.domain.speakers import Voice

RELEASES = "https://github.com/k2-fsa/sherpa-onnx/releases/download"
TURNS_URL = f"{RELEASES}/speaker-segmentation-models/sherpa-onnx-pyannote-segmentation-3-0.tar.bz2"
TURNS_MEMBER = "sherpa-onnx-pyannote-segmentation-3-0/model.onnx"
PRINTS_URL = f"{RELEASES}/speaker-recongition-models/wespeaker_en_voxceleb_resnet34_LM.onnx"
SHA256 = {
    TURNS_URL: "24615ee884c897d9d2ba09bb4d30da6bb1b15e685065962db5b02e76e4996488",
    PRINTS_URL: "ce2c5db3fb2c438f1d58de35577c951bc27ea0d41ef74968de4a480a1a59e39b",
}
SAMPLE_RATE = 16_000
SPLIT = 0.5  # distancia desde la que dos voces de un mismo trozo son personas distintas


def _files(models_dir: Path) -> tuple[Path, Path]:
    folder = models_dir / "speakers"
    return folder / "turns.onnx", folder / "voiceprint.onnx"


def installed(models_dir: Path) -> bool:
    return all(f.is_file() for f in _files(models_dir))


def _fetch(url: str) -> bytes:
    data = httpx.get(url, follow_redirects=True, timeout=300).raise_for_status().content
    if hashlib.sha256(data).hexdigest() != SHA256[url]:
        raise ValueError(f"{url} no es el archivo esperado")
    return data


def download(models_dir: Path) -> None:
    """Baja los modelos (33 MB) y comprueba que son los esperados."""
    turns, prints = _files(models_dir)
    turns.parent.mkdir(parents=True, exist_ok=True)
    with tarfile.open(fileobj=io.BytesIO(_fetch(TURNS_URL))) as tar:
        member = tar.extractfile(TURNS_MEMBER)
        if member is None:
            raise ValueError("Falta el modelo dentro del archivo descargado")
        turns.write_bytes(member.read())
    prints.write_bytes(_fetch(PRINTS_URL))


class SherpaDiarizer:
    def __init__(self, models_dir: Path, threads: int = 2):
        import sherpa_onnx as sherpa  # import perezoso: dependencia opcional

        turns, prints = _files(models_dir)
        voiceprint = sherpa.SpeakerEmbeddingExtractorConfig(model=str(prints), num_threads=threads)
        pyannote = sherpa.OfflineSpeakerSegmentationPyannoteModelConfig(model=str(turns))
        self._extractor: Any = sherpa.SpeakerEmbeddingExtractor(voiceprint)
        self._diarizer: Any = sherpa.OfflineSpeakerDiarization(
            sherpa.OfflineSpeakerDiarizationConfig(
                segmentation=sherpa.OfflineSpeakerSegmentationModelConfig(pyannote=pyannote, num_threads=threads),
                embedding=voiceprint,
                clustering=sherpa.FastClusteringConfig(num_clusters=-1, threshold=SPLIT),
            )
        )

    def voices(self, path: Path) -> list[Voice]:
        from faster_whisper.audio import decode_audio

        audio = decode_audio(str(path), sampling_rate=SAMPLE_RATE)
        turns: dict[int, list[tuple[float, float]]] = {}
        for t in self._diarizer.process(audio).sort_by_start_time():
            turns.setdefault(t.speaker, []).append((t.start, t.end))
        return [Voice(tuple(own), self._print(audio, own)) for own in turns.values()]

    def _print(self, audio: Any, turns: list[tuple[float, float]]) -> tuple[float, ...]:
        stream = self._extractor.create_stream()
        for start, end in turns:
            stream.accept_waveform(SAMPLE_RATE, audio[int(start * SAMPLE_RATE) : int(end * SAMPLE_RATE)])
        stream.input_finished()
        return tuple(self._extractor.compute(stream))
