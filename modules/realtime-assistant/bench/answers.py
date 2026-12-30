"""Cuánto tarda en verse una respuesta con cada forma de conseguirla (`make bench-answers`).

1. Respuestas preparadas, buscadas en este ordenador: por palabras y por significado (Ollama). Sin LLM.
2. Claude: con tu plan (`claude -p`, arrancándolo cada vez o dejándolo abierto) y con la API de pago.

A Claude solo se le envía el perfil inventado de `answers.json`: nada tuyo ni de ninguna reunión.
"""

import argparse
import json
import statistics
import time
from collections.abc import Callable, Sequence
from contextlib import AbstractContextManager
from functools import partial
from pathlib import Path
from typing import Any

import httpx

from bench.matching import Words, cosine
from bench.routes import Api, ClaudeCode, RouteUnavailable

LIMIT = 1.0  # segundos hasta las primeras palabras: con oír el final y transcribir (~1 s), quedan unos 2 en total
MODELS = ("claude-haiku-4-5", "claude-haiku-5-5")
QUESTIONS = (
    "¿Qué experiencia tienes con Kafka?",
    "¿Cómo diseñarías un sistema de pagos que no cobre dos veces?",
    "Cuéntame un problema de rendimiento que hayas resuelto.",
    "¿Cuándo no usarías microservicios?",
    "¿Cómo ayudas a crecer a un compañero júnior?",
)
SYSTEM = """Ayudas a un candidato durante una entrevista de trabajo. Escribe en español y en primera persona lo que
puede decir ahora mismo, en 2 o 3 frases, empezando por lo importante. No inventes experiencia que no esté en su perfil.
Perfil: """

type Scores = Callable[[str], list[float]]


def by_meaning(questions: Sequence[str], url: str, model: str) -> Scores:
    def embed(texts: Sequence[str]) -> list[list[float]]:
        body = {"model": model, "input": [f"task: sentence similarity | query: {t}" for t in texts], "keep_alive": "1h"}
        response = httpx.post(f"{url}/api/embed", json=body, timeout=300)
        if response.is_error:
            raise RouteUnavailable(f"Ollama respondió {response.status_code} (¿`ollama pull {model}`?)")
        vectors: list[list[float]] = response.json()["embeddings"]
        return vectors

    known = embed(questions)

    def scores(said: str) -> list[float]:
        vector = embed([said])[0]
        return [cosine(vector, k) for k in known]

    return scores


def measure_matching(name: str, scores: Scores, ids: Sequence[str], said: Sequence[tuple[str, str | None]]) -> str:
    """Una fila de la tabla. El umbral es el que más aciertos da sin enseñar nunca una respuesta que no toca."""
    found, times = [], []
    for text, expected in said:
        start = time.perf_counter()
        values = scores(text)
        times.append(time.perf_counter() - start)
        best = max(range(len(values)), key=values.__getitem__)
        ranked = sorted(dict.fromkeys(ids), key=lambda i: -max(v for v, of in zip(values, ids, strict=True) if of == i))
        found.append((values[best], ids[best], expected, expected in ranked[:3]))
    threshold = max((value for value, got, expected, _ in found if got != expected), default=0.0)
    known = [f for f in found if f[2] is not None]
    first = sum(got == expected for _, got, expected, _ in known)
    top3 = sum(in_top for *_, in_top in known)
    sure = sum(got == expected and value > threshold for value, got, expected, _ in known)
    total = len(known)
    return (
        f"| {name} | {statistics.median(times) * 1000:.1f} | {max(times) * 1000:.1f} | {first}/{total} | {top3}/{total}"
        f" | {sure}/{total} (parecido > {threshold:.2f}) |"
    )


def measure_claude(route: AbstractContextManager[Any], rounds: int) -> tuple[list[float], list[float], list[str]]:
    """Segundos hasta las primeras palabras y hasta el final, y las respuestas. La primera pregunta no cuenta."""
    first, done, answers = [], [], []
    with route as claude:
        for question in (QUESTIONS[-1], *(QUESTIONS * rounds)):
            start, seen, text = time.perf_counter(), None, ""
            for piece in claude.ask(question):
                seen = seen or time.perf_counter() - start
                text += piece
            if seen is None:
                raise RouteUnavailable("contestó sin texto")
            first.append(seen)
            done.append(time.perf_counter() - start)
            answers.append(f"**{question}** {text.strip()}")
    return first[1:], done[1:], answers[1 : len(QUESTIONS) + 1]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--data", type=Path, default=Path(__file__).with_name("answers.json"))
    parser.add_argument("--rounds", type=int, default=2, help=f"veces que se hacen las {len(QUESTIONS)} preguntas")
    parser.add_argument("--ollama", default="http://localhost:11434")
    parser.add_argument("--embedding", default="embeddinggemma")
    parser.add_argument("--no-claude", action="store_true", help="solo las respuestas preparadas: no sale nada")
    options = parser.parse_args()
    data = json.loads(options.data.read_text(encoding="utf-8"))

    pairs = [(p["id"], question) for p in data["prepared"] for question in p["questions"]]
    ids, questions = [i for i, _ in pairs], [q for _, q in pairs]
    print(f"## Respuestas preparadas ({len(data['prepared'])}, sin LLM)\n")
    print("| Cómo se busca | ms | El peor | Acierta la primera | Entre las 3 primeras | Segura, sin fallar nunca |")
    print("|---|---:|---:|---:|---:|---:|")
    print(measure_matching("Por palabras", Words(questions).scores, ids, data["said"]), flush=True)
    try:
        meaning = by_meaning(questions, options.ollama, options.embedding)
        print(measure_matching(f"Por significado ({options.embedding})", meaning, ids, data["said"]), flush=True)
    except (httpx.HTTPError, RouteUnavailable) as e:
        print(f"| Por significado | no se pudo medir: {str(e) or type(e).__name__} |||||")
    if options.no_claude:
        return

    system = SYSTEM + data["profile"]
    routes: list[tuple[str, Callable[[], AbstractContextManager[Any]]]] = []
    for model in MODELS:
        routes += [
            (f"Plan, arrancando cada vez · {model}", partial(ClaudeCode, model, system, keep_open=False)),
            (f"Plan, siempre abierto · {model}", partial(ClaudeCode, model, system, keep_open=True)),
            (f"API de pago · {model}", partial(Api, model, system)),
        ]
    print(f"\n## Claude ({options.rounds * len(QUESTIONS)} preguntas por fila, en segundos)\n")
    print(f"| Cómo se pregunta | Primeras palabras | La más lenta | Termina | ¿Menos de {LIMIT:.0f} s? |")
    print("|---|---:|---:|---:|---|")
    samples = []
    for name, build in routes:
        try:
            first, done, answers = measure_claude(build(), options.rounds)
        except RouteUnavailable as e:
            print(f"| {name} | no se pudo medir: {e} ||||", flush=True)
            continue
        median = statistics.median(first)
        verdict = "sí" if median <= LIMIT else "no"
        print(f"| {name} | {median:.2f} | {max(first):.2f} | {statistics.median(done):.2f} | {verdict} |", flush=True)
        samples.append((name, answers))
    for name, answers in samples:
        print(f"\n### {name}\n", *answers, sep="\n")


if __name__ == "__main__":
    main()
