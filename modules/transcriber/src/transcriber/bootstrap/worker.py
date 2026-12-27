"""Punto de entrada del worker: `python -m transcriber.bootstrap.worker`."""

import logging
import signal
import threading
from collections.abc import Callable

from sqlalchemy.orm import Session

from transcriber.application.pipeline import run_analysis, run_transcription
from transcriber.application.runtime import Runtime
from transcriber.bootstrap import get_runtime
from transcriber.config import get_settings

log = logging.getLogger("worker")


def loop(name: str, step: Callable[[Session, Runtime], bool], rt: Runtime, stop: threading.Event) -> None:
    """Repite `step` hasta que se pida parar. Un error (p. ej. la base de datos caída) no tumba el worker."""
    wait = get_settings().worker_poll_seconds
    while not stop.is_set():
        try:
            with rt.session() as session:
                busy = step(session, rt)
        except Exception:
            log.exception("Error en el bucle de %s; se reintenta", name)
            busy = False
        if not busy:
            stop.wait(wait)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    rt = get_runtime()
    rt.init_db()
    s = get_settings()
    stop = threading.Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: stop.set())
    log.info("Worker iniciado (transcriber=%s, modelo=%s)", s.transcriber, s.whisper_model)
    # daemon: si la parada llega a mitad de un resumen no se le espera; su arriendo caduca y se repite.
    threading.Thread(target=loop, args=("resúmenes", run_analysis, rt, stop), daemon=True).start()
    loop("transcripción", run_transcription, rt, stop)


if __name__ == "__main__":
    main()
