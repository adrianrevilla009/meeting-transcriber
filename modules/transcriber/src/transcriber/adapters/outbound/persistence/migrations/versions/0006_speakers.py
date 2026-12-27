"""Quién habla: las voces distintas de cada reunión y qué frase dijo cada una."""

import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("segments", sa.Column("speaker", sa.Integer(), nullable=True))
    op.create_table(
        "speakers",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("meeting_id", sa.Integer(), sa.ForeignKey("meetings.id", ondelete="CASCADE"), nullable=False),
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(100), nullable=False, server_default=""),
        sa.Column("voiceprint", sa.Text(), nullable=True),
    )
    op.create_index("uq_speakers_meeting_number", "speakers", ["meeting_id", "number"], unique=True)


def downgrade() -> None:
    op.drop_table("speakers")
    op.drop_column("segments", "speaker")
