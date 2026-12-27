"""Entorno de Alembic. `database.init_db` le pasa una conexión ya abierta; con la CLI crea la suya."""

from alembic import context
from sqlalchemy import Connection

from transcriber.adapters.outbound.persistence.database import get_engine
from transcriber.domain import models  # noqa: F401  (registra las tablas en Base.metadata)
from transcriber.domain.base import Base


def run(connection: Connection) -> None:
    context.configure(connection=connection, target_metadata=Base.metadata, compare_type=True)
    with context.begin_transaction():
        context.run_migrations()


given: Connection | None = context.config.attributes.get("connection")
if given is not None:
    run(given)
else:
    with get_engine().begin() as conn:
        run(conn)
