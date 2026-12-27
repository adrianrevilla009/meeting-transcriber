"""Arriendos: quien procesa un trabajo late cada poco; si deja de hacerlo, el trabajo vuelve a estar disponible."""

import logging
import threading
from collections.abc import Callable
from types import TracebackType

from transcriber.config import get_settings

log = logging.getLogger("pipeline")


class Heartbeat:
    """Mientras dura el bloque `with`, renueva el arriendo desde otro hilo."""

    def __init__(self, renew: Callable[[], None]):
        self._renew = renew
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._beat, name="heartbeat", daemon=True)

    def __enter__(self) -> "Heartbeat":
        self._thread.start()
        return self

    def __exit__(self, kind: type[BaseException] | None, exc: BaseException | None, tb: TracebackType | None) -> None:
        self._stop.set()
        self._thread.join()

    def _beat(self) -> None:
        while not self._stop.wait(get_settings().worker_lease_seconds / 4):
            try:
                self._renew()
            except Exception:
                log.exception("No se pudo renovar el arriendo; se vuelve a intentar")
