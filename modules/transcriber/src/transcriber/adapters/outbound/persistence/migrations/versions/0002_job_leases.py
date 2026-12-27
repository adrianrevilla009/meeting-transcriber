"""Trabajos con arriendo: un trozo o un resumen a medias se recupera, y un trozo repetido no se guarda dos veces."""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

TZ = sa.DateTime(timezone=True)


def upgrade() -> None:
    op.add_column("chunks", sa.Column("attempts", sa.Integer, nullable=False, server_default="0"))
    op.add_column("chunks", sa.Column("available_at", TZ))
    op.add_column("chunks", sa.Column("claimed_at", TZ))
    op.add_column("chunks", sa.Column("claimed_by", sa.String(32)))
    op.add_column("meetings", sa.Column("analysis_attempts", sa.Integer, nullable=False, server_default="0"))
    op.add_column("meetings", sa.Column("analysis_claimed_at", TZ))
    op.add_column("meetings", sa.Column("analysis_claimed_by", sa.String(32)))
    # Los repetidos que ya existan se renumeran en negativo (no se borra nada: pueden tener segmentos).
    op.execute(
        "UPDATE chunks SET seq = -id WHERE EXISTS (SELECT 1 FROM chunks o WHERE o.meeting_id = chunks.meeting_id"
        " AND o.source = chunks.source AND o.seq = chunks.seq AND o.id < chunks.id)"
    )
    op.create_index("uq_chunks_meeting_source_seq", "chunks", ["meeting_id", "source", "seq"], unique=True)


def downgrade() -> None:
    op.drop_index("uq_chunks_meeting_source_seq", "chunks")
    for column in ("analysis_claimed_by", "analysis_claimed_at", "analysis_attempts"):
        op.drop_column("meetings", column)
    for column in ("claimed_by", "claimed_at", "available_at", "attempts"):
        op.drop_column("chunks", column)
