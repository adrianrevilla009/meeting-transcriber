"""Compara ajustes de Whisper en este ordenador, con tu voz o con la grabación de ejemplo (`make bench-whisper`).

Dice cuánto tarda cada uno por minuto de audio y cuántas palabras falla respecto al texto correcto.
"""

import argparse
import re
import time
import wave
from pathlib import Path

from transcriber.adapters.outbound.transcription.faster_whisper import FasterWhisperTranscriber
from transcriber.config import Settings
from transcriber.domain.text import fold

FIXTURES = Path(__file__).parent.parent / "tests/fixtures"


def words(text: str) -> list[str]:
    return re.findall(r"\w+", fold(text))


def word_error_rate(expected: list[str], got: list[str]) -> float:
    """Palabras cambiadas, de más o de menos, entre las que se dijeron (distancia de Levenshtein)."""
    row = list(range(len(got) + 1))
    for i, right in enumerate(expected, 1):
        previous, row[0] = row[0], i
        for j, word in enumerate(got, 1):
            previous, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, previous + (right != word))
    return row[-1] / max(1, len(expected))


def main() -> None:
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("--audio", type=Path, default=FIXTURES / "speech_es.wav")
    args.add_argument("--text", type=Path, default=FIXTURES / "speech_es.txt", help="lo que se dice en el audio")
    args.add_argument("--models", default="small", help="separados por comas; tienen que estar descargados")
    options = args.parse_args()

    expected = words(options.text.read_text(encoding="utf-8"))
    with wave.open(str(options.audio)) as audio:
        minutes = audio.getnframes() / audio.getframerate() / 60

    print(f"{options.audio.name}: {minutes * 60:.0f} s de audio, {len(expected)} palabras\n")
    print("| Modelo | Haz | Lotes | Segundos por minuto de audio | Palabras falladas |\n|---|---:|---:|---:|---:|")
    for model in options.models.split(","):
        for beam, batch in ((5, 0), (1, 0), (5, 8)):
            try:
                whisper = FasterWhisperTranscriber(
                    Settings(whisper_model=model, whisper_beam_size=beam, whisper_batch_size=batch)
                )
            except Exception as e:
                how = f"`make whisper-model MT_WHISPER_MODEL={model}`"
                print(f"| {model} | sin descargar: {how} ({type(e).__name__}) |")
                break
            start = time.perf_counter()
            got = words(" ".join(s.text for s in whisper.transcribe(options.audio)))
            seconds = (time.perf_counter() - start) / minutes
            print(f"| {model} | {beam} | {batch or 'no'} | {seconds:.1f} | {word_error_rate(expected, got):.1%} |")


if __name__ == "__main__":
    main()
