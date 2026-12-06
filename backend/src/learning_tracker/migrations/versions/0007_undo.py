"""Undo: actions can be marked undone; mastery events can be voided (kept as history).

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-06 09:36:30.529811
"""

from collections.abc import Sequence

import sqlalchemy as sa
import sqlmodel
from alembic import op


revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("actionlog", schema=None) as batch_op:
        batch_op.add_column(sa.Column("undone_at", sqlmodel.sql.sqltypes.UTCDateTime(), nullable=True))

    with op.batch_alter_table("masteryevent", schema=None) as batch_op:
        batch_op.add_column(sa.Column("voided_at", sqlmodel.sql.sqltypes.UTCDateTime(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("masteryevent", schema=None) as batch_op:
        batch_op.drop_column("voided_at")

    with op.batch_alter_table("actionlog", schema=None) as batch_op:
        batch_op.drop_column("undone_at")
