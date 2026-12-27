"""Índices de búsqueda: por significado de las palabras (español, sin tildes) y por fragmentos de palabra.

Solo en PostgreSQL; SQLite (los tests) busca recorriendo la tabla.
"""

from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None

UP = (
    "CREATE EXTENSION IF NOT EXISTS unaccent",
    "CREATE EXTENSION IF NOT EXISTS pg_trgm",
    # «reunion», «reunión» y «reuniones» son la misma palabra.
    "CREATE TEXT SEARCH CONFIGURATION mt_es (COPY = spanish)",
    "ALTER TEXT SEARCH CONFIGURATION mt_es ALTER MAPPING FOR hword, hword_part, word WITH unaccent, spanish_stem",
    "CREATE INDEX ix_segments_words ON segments USING gin (to_tsvector('mt_es'::regconfig, text))",
    # unaccent() no es IMMUTABLE porque su diccionario podría cambiar; aquí se fija para poder indexarla.
    "CREATE FUNCTION mt_fold(value text) RETURNS text LANGUAGE sql IMMUTABLE PARALLEL SAFE STRICT"
    " AS $$ SELECT lower(public.unaccent('public.unaccent'::regdictionary, value)) $$",
    "CREATE INDEX ix_segments_fragments ON segments USING gin (mt_fold(text) gin_trgm_ops)",
)
DOWN = (
    "DROP INDEX ix_segments_fragments",
    "DROP FUNCTION mt_fold(text)",
    "DROP INDEX ix_segments_words",
    "DROP TEXT SEARCH CONFIGURATION mt_es",
)


def upgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        for statement in UP:
            op.execute(statement)


def downgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        for statement in DOWN:
            op.execute(statement)
