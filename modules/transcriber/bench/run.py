"""Mide lo que nota quien usa la herramienta, con un año de reuniones guardado (`make bench`).

Crea una base PostgreSQL nueva en el servidor de MT_BENCH_DATABASE_URL (nunca toca otra), la llena siempre igual y mide
la API de verdad, petición a petición. `--check` falla si algo pasa de su límite: lo usa el CI para que no empeore.
"""

import argparse
import os
import random
import statistics
import sys
import tempfile
import time
from collections.abc import Callable
from datetime import timedelta

from sqlalchemy import create_engine, insert, text
from sqlalchemy.engine import make_url

BASE = "mt_bench"
MEETINGS, LINES = 240, 900  # un año: una reunión de 45 minutos cada día laborable
LONG_LINES = 2400  # la reunión en directo: 2 horas

WORDS = """
proyecto cliente reunión entrega presupuesto migración servidor pantalla usuario factura contrato semana equipo diseño
prueba error cambio versión plazo coste riesgo informe datos seguridad acuerdo propuesta revisión tarea calendario
integración producto ventas soporte llamada documento decisión pendiente mañana jueves marzo sistema
""".split()  # noqa: SIM905

# Límites de la mediana en ms y del tamaño en KB. Se comprueba la mediana, no el percentil 95: en un ejecutor compartido
# del CI, una sola pausa de la máquina ya dispara el percentil sin que la API haya cambiado.
LIMITS = {
    "Lista de reuniones": (60, 80),
    "Vista en directo: cada actualización": (40, 30),
    "Abrir una reunión de 2 h": (200, 600),
    "Buscar una palabra corriente": (150, 40),
    "Buscar una palabra que no está": (40, 1),
}


def fresh_database(server: str) -> str:
    admin = create_engine(server, isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        conn.execute(text(f"DROP DATABASE IF EXISTS {BASE} WITH (FORCE)"))
        conn.execute(text(f"CREATE DATABASE {BASE}"))
    admin.dispose()
    return make_url(server).set(database=BASE).render_as_string(hide_password=False)


def fill() -> int:
    from transcriber.adapters.outbound.persistence.database import get_engine
    from transcriber.adapters.outbound.persistence.tables import ChunkRow, MeetingRow, SegmentRow
    from transcriber.domain.models import ChunkStatus, MeetingStatus, utcnow

    rng = random.Random(7)  # noqa: S311
    now = utcnow()

    def phrase() -> str:
        return " ".join(rng.choices(WORDS, k=rng.randint(6, 22))).capitalize() + "."

    with get_engine().begin() as conn:
        for i in range(1, MEETINGS + 1):
            live = i == MEETINGS
            started = now - timedelta(days=(MEETINGS - i) * 1.4)
            conn.execute(
                insert(MeetingRow).values(
                    id=i,
                    title=f"Reunión de {rng.choice(WORDS)} {i}",
                    project=rng.choice(["pagos", "web", "rrhh"]),
                    status=MeetingStatus.recording if live else MeetingStatus.done,
                    analysis_status="pending" if live else "done",
                    created_at=started,
                    finished_at=None if live else started + timedelta(minutes=45),
                    summary=None if live else "\n".join(f"- {phrase()}" for _ in range(15)),
                )
            )
            conn.execute(insert(ChunkRow).values(id=i, meeting_id=i, seq=0, source="mix", status=ChunkStatus.done))
            conn.execute(
                insert(SegmentRow),
                [
                    {
                        "meeting_id": i,
                        "chunk_id": i,
                        "source": "mic" if k % 3 == 0 else "system",
                        "start": k * 3.0,
                        "end": k * 3.0 + 2.8,
                        "text": phrase(),
                        "avg_logprob": -0.2,
                        "no_speech_prob": 0.01,
                    }
                    for k in range(LONG_LINES if live else LINES)
                ],
            )
        for table in ("meetings", "chunks", "segments"):
            conn.execute(text(f"SELECT setval('{table}_id_seq', (SELECT max(id) FROM {table}))"))  # noqa: S608
    with get_engine().connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
        conn.execute(text("ANALYZE"))
    return MEETINGS


def measure(name: str, call: Callable[[], int], rounds: int) -> tuple[str, float, float, float]:
    call()  # la primera no cuenta: cachés frías
    times, size = [], 0
    for _ in range(rounds):
        t = time.perf_counter()
        size = call()
        times.append((time.perf_counter() - t) * 1000)
    return name, statistics.median(times), statistics.quantiles(times, n=20, method="inclusive")[-1], size / 1024


def main() -> None:
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("--check", action="store_true", help="falla si se pasa un límite")
    args.add_argument("--rounds", type=int, default=30)
    options = args.parse_args()

    server = os.environ.get("MT_BENCH_DATABASE_URL")
    if not server:
        sys.exit("Define MT_BENCH_DATABASE_URL (un servidor PostgreSQL; se crea y borra la base mt_bench)")
    os.environ.update(
        MT_DATABASE_URL=fresh_database(server),
        MT_API_TOKEN="bench",  # noqa: S106
        MT_AUDIO_DIR=tempfile.mkdtemp(),
        MT_ANALYZER="none",
    )

    from fastapi.testclient import TestClient

    from transcriber.bootstrap.api import app

    with TestClient(app, headers={"Authorization": "Bearer bench"}) as client:
        live = fill()

        def get(path: str) -> Callable[[], int]:
            def call() -> int:
                response = client.get(path)
                response.raise_for_status()
                return len(response.content)

            return call

        last = client.get(f"/meetings/{live}/segments?after_id=0&limit=1000").json()[-1]["id"] + LONG_LINES - 1000
        cases = {
            "Lista de reuniones": "/meetings",
            "Vista en directo: cada actualización": f"/meetings/{live}/segments?after_id={last - 55}",
            "Abrir una reunión de 2 h": f"/meetings/{live}/transcript?format=json",
            "Buscar una palabra corriente": "/search?q=presupuesto&limit=100",
            "Buscar una palabra que no está": "/search?q=bizantino&limit=100",
        }
        results = [measure(name, get(path), options.rounds) for name, path in cases.items()]

    print(f"\n{MEETINGS} reuniones, {(MEETINGS - 1) * LINES + LONG_LINES} frases. Milisegundos por petición.\n")
    print("| Qué | Mediana | p95 | Tamaño |\n|---|---:|---:|---:|")
    slow = []
    for name, median, p95, kb in results:
        print(f"| {name} | {median:.1f} ms | {p95:.1f} ms | {kb:.1f} KB |")
        max_ms, max_kb = LIMITS[name]
        if median > max_ms or kb > max_kb:
            slow.append(f"{name}: {median:.0f} ms y {kb:.0f} KB (límite {max_ms} ms y {max_kb} KB)")
    if slow and options.check:
        sys.exit("\nDemasiado lento o pesado:\n" + "\n".join(slow))


if __name__ == "__main__":
    main()
