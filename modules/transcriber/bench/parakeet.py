"""Mide Parakeet v3, un transcriptor local más rápido que Whisper, en este ordenador (`make bench-parakeet`).

Da los mismos números que `make bench-whisper` para compararlos, y lo que tarda una pregunta de 8 segundos: es la espera
desde que se detecta la pausa hasta que hay texto. Modelo de NVIDIA (CC-BY 4.0), convertido por sherpa-onnx.
"""

import argparse
import hashlib
import statistics
import tarfile
import tempfile
import time
import wave
from pathlib import Path
from typing import Any

import httpx
import numpy as np
from bench.whisper import FIXTURES, word_error_rate, words

NAME = "sherpa-onnx-nemo-parakeet-tdt-0.6b-v3-int8"
URL = f"https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/{NAME}.tar.bz2"
SHA256 = "45894326b0394a80b928be7f80dad937e94275acd0ebbd8de356c95f4d539f9d"
ROUNDS = 5


def download(folder: Path) -> Path:
    """Baja el modelo (488 MB) la primera vez y comprueba que es el esperado."""
    model = folder / NAME
    if model.is_dir():
        return model
    folder.mkdir(parents=True, exist_ok=True)
    print("Descargando Parakeet (488 MB)...", flush=True)
    digest = hashlib.sha256()
    with tempfile.TemporaryDirectory(dir=folder) as temporary:
        archive = Path(temporary) / "modelo.tar.bz2"
        with archive.open("wb") as file, httpx.stream("GET", URL, follow_redirects=True, timeout=300) as response:
            for block in response.raise_for_status().iter_bytes():
                digest.update(block)
                file.write(block)
        if digest.hexdigest() != SHA256:
            raise ValueError(f"{URL} no es el archivo esperado")
        with tarfile.open(archive) as tar:
            tar.extractall(temporary, filter="data")
        (Path(temporary) / NAME).rename(model)  # al final: una descarga a medias no parece un modelo
    return model


def samples(path: Path) -> tuple[int, Any]:
    with wave.open(str(path)) as audio:
        if audio.getnchannels() != 1 or audio.getsampwidth() != 2:
            raise ValueError(f"{path} tiene que ser un WAV mono de 16 bits")
        data = np.frombuffer(audio.readframes(audio.getnframes()), np.int16)
        return audio.getframerate(), data.astype(np.float32) / 32768


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--audio", type=Path, default=FIXTURES / "speech_es.wav")
    parser.add_argument("--text", type=Path, default=FIXTURES / "speech_es.txt", help="lo que se dice en el audio")
    parser.add_argument("--models-dir", type=Path, default=Path("data/models"))
    parser.add_argument("--threads", type=int, default=4)
    options = parser.parse_args()

    import sherpa_onnx

    model = download(options.models_dir)
    recognizer = sherpa_onnx.OfflineRecognizer.from_transducer(
        **{part: str(model / f"{part}.int8.onnx") for part in ("encoder", "decoder", "joiner")},
        tokens=str(model / "tokens.txt"),
        num_threads=options.threads,
        model_type="nemo_transducer",
    )

    def transcribe(path: Path) -> tuple[float, float, str]:
        """Duración del audio, segundos que se tarda (mediana, tras una vuelta de calentamiento) y texto."""
        rate, audio = samples(path)
        times, text = [], ""
        for _ in range(ROUNDS + 1):
            stream = recognizer.create_stream()
            stream.accept_waveform(rate, audio)
            start = time.perf_counter()
            recognizer.decode_stream(stream)
            times.append(time.perf_counter() - start)
            text = stream.result.text
        return len(audio) / rate, statistics.median(times[1:]), text

    length, spent, text = transcribe(options.audio)
    errors = word_error_rate(words(options.text.read_text(encoding="utf-8")), words(text))
    print(f"\n{options.audio.name}: {length:.0f} s de audio, {options.threads} hilos\n")
    print("| Modelo | Segundos por minuto de audio | Palabras falladas |\n|---|---:|---:|")
    print(f"| Parakeet v3 | {spent / length * 60:.1f} | {errors:.1%} |\n")
    length, spent, text = transcribe(FIXTURES / "question_es.wav")
    print(f"Una pregunta de {length:.0f} s tarda {spent:.2f} s en ser texto: «{text.strip()}»")


if __name__ == "__main__":
    main()
