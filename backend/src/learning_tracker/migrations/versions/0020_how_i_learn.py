"""How I learn: a Markdown page on the learner profile. The suggestion type gains REPLAN;
SQLite stores enums as plain text, so no column change for it.

Revision ID: 0020
Revises: 0019
Create Date: 2026-12-13 19:13:38.483127
"""

from collections.abc import Sequence

import sqlalchemy as sa
import sqlmodel
from alembic import op


revision: str = "0020"
down_revision: str | Sequence[str] | None = "0019"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("learnerprofile", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column("how_i_learn", sqlmodel.sql.sqltypes.AutoString(), server_default="", nullable=False)
        )


def downgrade() -> None:
    with op.batch_alter_table("learnerprofile", schema=None) as batch_op:
        batch_op.drop_column("how_i_learn")
