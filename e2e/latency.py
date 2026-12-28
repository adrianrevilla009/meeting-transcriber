"""Tiempo desde que se envía un trozo de audio hasta que aparece la respuesta del asistente.

    python e2e/latency.py                    # con el transcriptor y el LLM falsos (CI): mide la fontanería y exige límites
    python e2e/latency.py --audio voz.wav    # con Whisper y el LLM de verdad: solo informa (make latency)

Recorre el camino completo, como la web: subida por nginx, cola, worker, asistente, filtro de privacidad y LLM. Cada
vuelta usa una reunión nueva, que se borra al acabar, y se envía en un momento distinto del ciclo de espera de los
servicios. Lo que tarda el navegador en llenar el trozo (hasta 12 s con el asistente) no se incluye: es hablar.
"""

import argparse
import json
import statistics
import sys
import threading
import time
import wave
from pathlib import Path

import httpx
from tests.helpers import WEB, bearer, new_meeting, wait_until

QUESTION = "¿Cuándo podemos tener el informe final?"
ACCEPTED, TEXT, DETECTED, FIRST, DONE = STAGES = (
    "El servidor confirma el audio",
    "Aparece el texto",
    "Se detecta la pregunta",
    "Empieza la respuesta",
    "Termina la respuesta",
)
# Límites de la mediana, en segundos desde el envío, con los modelos falsos. Casi todo es esperar al siguiente vistazo
# del worker (cada 2 s) y del asistente (cada 1,5 s).
LIMITS = {ACCEPTED: 0.3, TEXT: 2.0, DETECTED: 3.5, FIRST: 4.0, DONE: 4.0}
WORST = 8.0  # ninguna vuelta puede tardar más en terminar
EVENTS = {"question": DETECTED, "answer_chunk": FIRST, "answer_done": DONE}


class Round:
    """Una reunión, un trozo con una pregunta y el momento en que llega cada cosa."""

    def __init__(self, web: httpx.Client, chunk: tuple[str, bytes, str], timeout: float):
        self.web, self.chunk, self.timeout = web, chunk, timeout
        self.at: dict[str, float] = {}
        self.error = ""
        self.finished = threading.Event()

    def listen(self, meeting_id: int) -> None:
        """El flujo de eventos que lee la web."""
        try:
            with (
                httpx.Client(base_url=WEB, headers=bearer(), timeout=self.timeout) as client,
                client.stream("GET", f"/assistant/v1/meetings/{meeting_id}/events") as events,
            ):
                for line in events.iter_lines():
                    if not line.startswith("data: "):
                        continue
                    event = json.loads(line[6:])
                    if stage := EVENTS.get(event["type"]):
                        self.at.setdefault(stage, time.monotonic())
                    if event["type"] == "error":
                        self.error = event["error"]
                    if event["type"] in ("answer_done", "error"):
                        return
        except httpx.HTTPError as e:
            self.error = type(e).__name__
        finally:
            self.finished.set()

    def run(self, pause: float) -> dict[str, float]:
        meeting_id = new_meeting(self.web, "Medir la respuesta")
        try:
            self.web.post(f"/assistant/v1/meetings/{meeting_id}/follow").raise_for_status()
            threading.Thread(target=self.listen, args=(meeting_id,), daemon=True).start()
            time.sleep(pause)
            start = time.monotonic()
            self.web.post(
                f"/api/meetings/{meeting_id}/chunks",
                files={"file": self.chunk},
                data={"seq": "0", "offset_seconds": "0", "source": "system"},
            ).raise_for_status()
            self.at[ACCEPTED] = time.monotonic()
            while time.monotonic() - start < self.timeout and not (TEXT in self.at and self.finished.is_set()):
                if TEXT not in self.at and self.web.get(f"/api/meetings/{meeting_id}/segments").json():
                    self.at[TEXT] = time.monotonic()
                time.sleep(0.05)
            return {stage: at - start for stage, at in self.at.items()}
        finally:
            self.web.delete(f"/assistant/v1/meetings/{meeting_id}/follow")
            self.web.delete(f"/api/meetings/{meeting_id}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--audio", type=Path, help="WAV con una pregunta: usa los modelos de verdad y no exige límites")
    parser.add_argument("--rounds", type=int, default=0, help="por defecto 15, o 3 con --audio")
    options = parser.parse_args()
    audio: Path | None = options.audio
    rounds = options.rounds or (3 if audio else 15)
    chunk = (audio.name, audio.read_bytes(), "audio/wav") if audio else ("chunk.txt", QUESTION.encode(), "text/plain")

    results = []
    with httpx.Client(base_url=WEB, headers=bearer(), timeout=30) as web:
        for path in ("/api/health", "/assistant/health"):
            wait_until(lambda p=path: web.get(p).status_code == 200, 60, what=f"{path} (¿make assistant-up?)")
        for i in range(rounds):
            one = Round(web, chunk, 300 if audio else 30)
            times = one.run(pause=0.5 + 2 * i / rounds)
            if missing := [s for s in STAGES if s not in times]:
                print(f"Vuelta {i + 1}: no llegó «{missing[0]}» ({one.error or 'sin respuesta a tiempo'})")
                return 1
            results.append(times)

    models = "Whisper y LLM de verdad" if audio else "transcriptor y LLM falsos, que contestan al instante"
    print(f"\nSegundos desde que se envía el audio. {rounds} vueltas; {models}.\n")
    print("| Qué | Mediana | La más lenta | Límite de la mediana |\n|---|---:|---:|---:|")
    slow = []
    for stage in STAGES:
        times = [r[stage] for r in results]
        median, limit = statistics.median(times), None if audio else LIMITS[stage]
        print(f"| {stage} | {median:.2f} | {max(times):.2f} | {limit or '-'} |")
        if limit and median > limit:
            slow.append(f"{stage}: {median:.2f} s (límite {limit} s)")
    worst = max(r[DONE] for r in results)
    if audio:
        with wave.open(str(audio)) as sound:
            seconds = sound.getnframes() / sound.getframerate()
        spent = statistics.median(r[TEXT] for r in results)
        print(f"\nEl audio dura {seconds:.0f} s y su texto tarda {spent:.0f} s.", end=" ")
        print("Sigue el ritmo de la reunión." if spent < seconds else "Se irá retrasando: prueba un modelo más rápido.")
    elif worst > WORST:
        slow.append(f"La vuelta más lenta: {worst:.2f} s (límite {WORST} s)")
    if slow:
        print("\nDemasiado lento:", *slow, sep="\n")
    return 1 if slow else 0


if __name__ == "__main__":
    sys.exit(main())
