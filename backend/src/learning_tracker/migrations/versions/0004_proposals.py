"""Proposals: coverage impact, source, decision note and resulting goal version.

The suggestion type gains ADJUST; SQLite stores enums as plain text, so no column change.

Revision ID: 0004
Revises: 0003
"""

from collections.abc import Sequence

import sqlalchemy as sa
import sqlmodel
from alembic import op

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("suggestion") as batch_op:
        batch_op.add_column(sa.Column("impact", sa.JSON(), nullable=False, server_default="{}"))
        batch_op.add_column(sa.Column("source", sqlmodel.sql.sqltypes.AutoString(), nullable=False, server_default=""))
        batch_op.add_column(
            sa.Column("decision_note", sqlmodel.sql.sqltypes.AutoString(), nullable=False, server_default="")
        )
        batch_op.add_column(sa.Column("goal_version", sa.Integer(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("suggestion") as batch_op:
        for name in ("goal_version", "decision_note", "source", "impact"):
            batch_op.drop_column(name)
