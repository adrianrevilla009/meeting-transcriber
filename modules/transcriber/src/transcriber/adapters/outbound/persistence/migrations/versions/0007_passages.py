"""Búsqueda por significado: trozos de conversación con su vector (pgvector)."""

import sqlalchemy as sa
from alembic import op

from transcriber.adapters.outbound.persistence.vectors import Vector

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.add_column("meetings", sa.Column("indexed_with", sa.String(100), nullable=True))
    op.create_table(
        "passages",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("meeting_id", sa.Integer(), sa.ForeignKey("meetings.id", ondelete="CASCADE"), nullable=False),
        sa.Column("segment_id", sa.Integer(), sa.ForeignKey("segments.id", ondelete="CASCADE"), nullable=False),
        sa.Column("model", sa.String(100), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("embedding", Vector(), nullable=False),
    )
    op.create_index("ix_passages_meeting_id", "passages", ["meeting_id"])


def downgrade() -> None:
    op.drop_table("passages")
    op.drop_column("meetings", "indexed_with")
