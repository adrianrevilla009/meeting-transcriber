"""Arriendos: quien procesa un trabajo late cada poco; si deja de hacerlo, el trabajo vuelve a estar disponible."""

import logging
import threading
import uuid
from collections.abc import Callable
from datetime import datetime, timedelta
from types import TracebackType

from sqlalchemy import ColumnElement, or_, update
from sqlalchemy.orm import InstrumentedAttribute, Session

from transcriber.config import get_settings
from transcriber.domain.models import utcnow

log = logging.getLogger("pipeline")


def new_owner() -> str:
    return uuid.uuid4().hex


def expired(claimed_at: InstrumentedAttribute[datetime | None], now: datetime) -> ColumnElement[bool]:
    return or_(claimed_at.is_(None), claimed_at < now - timedelta(seconds=get_settings().worker_lease_seconds))


class Heartbeat:
    """Mientras dura el bloque `with`, renueva el arriendo desde otro hilo y con su propia sesión."""

    def __init__(
        self,
        new_session: Callable[[], Session],
        column: InstrumentedAttribute[datetime | None],
        *where: ColumnElement[bool],
    ):
        self._new_session = new_session
        self._column = column
        self._where = where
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
                with self._new_session() as session:
                    session.execute(update(self._column.class_).where(*self._where).values({self._column: utcnow()}))
                    session.commit()
            except Exception:
                log.exception("No se pudo renovar el arriendo")
