"""Adaptador de persistencia: motor y sesiones de SQLAlchemy (Postgres en producción, SQLite en tests)."""

from pathlib import Path
from typing import Any

from alembic import command
from alembic.config import Config
from sqlalchemy import Connection, Engine, create_engine, event, inspect, text
from sqlalchemy.orm import Session, sessionmaker

from transcriber.adapters.outbound.persistence.vectors import cosine_distance
from transcriber.config import get_settings
from transcriber.domain.text import fold

_MIGRATION_LOCK = 7_020_417  # clave cualquiera, fija, del cerrojo de PostgreSQL

_engine: Engine | None = None
_SessionLocal: sessionmaker[Session] | None = None


def get_engine() -> Engine:
    global _engine, _SessionLocal
    if _engine is None:
        url = get_settings().database_url
        kwargs = {"connect_args": {"check_same_thread": False}} if url.startswith("sqlite") else {}
        _engine = create_engine(url, pool_pre_ping=True, **kwargs)
        if _engine.dialect.name == "sqlite":
            event.listen(_engine, "connect", _sqlite_functions)
        _SessionLocal = sessionmaker(bind=_engine, expire_on_commit=False)
    return _engine


def _sqlite_functions(connection: Any, _: object) -> None:
    connection.create_function("mt_distance", 2, cosine_distance, deterministic=True)
    connection.create_function("mt_fold", 1, fold, deterministic=True)  # en PostgreSQL la crea una migración


def new_session() -> Session:
    get_engine()
    if _SessionLocal is None:  # get_engine() siempre lo inicializa
        raise RuntimeError("Base de datos no inicializada")
    return _SessionLocal()


def init_db() -> None:
    """Lleva el esquema a la última versión. La API y el worker arrancan a la vez: el cerrojo los pone en fila."""
    with get_engine().begin() as conn:
        if conn.dialect.name == "postgresql":
            conn.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": _MIGRATION_LOCK})
        config = alembic_config()
        config.attributes["connection"] = conn
        tables = set(inspect(conn).get_table_names())
        if "meetings" in tables and "alembic_version" not in tables:
            _adopt(conn)
            command.stamp(config, "0001")
        command.upgrade(config, "head")


def alembic_config() -> Config:
    config = Config()
    config.set_main_option("script_location", str(Path(__file__).parent / "migrations"))
    return config


def _adopt(conn: Connection) -> None:
    """Base creada antes de tener migraciones: iguala la columna que algunas no llegaron a tener."""
    if "summary" not in {c["name"] for c in inspect(conn).get_columns("meetings")}:
        conn.execute(text("ALTER TABLE meetings ADD COLUMN summary TEXT"))


def reset_engine() -> None:
    """Solo para tests."""
    global _engine, _SessionLocal
    if _engine is not None:
        _engine.dispose()
    _engine = None
    _SessionLocal = None
