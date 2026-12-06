"""Daily plans: block title, start time, reason, learner note and completion time.

Revision ID: 0003
Revises: 0002
"""

from collections.abc import Sequence

import sqlalchemy as sa
import sqlmodel
from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("dailyplan") as batch_op:
        batch_op.add_column(
            sa.Column(
                "updated_at", sqlmodel.sql.sqltypes.UTCDateTime(), nullable=False, server_default=sa.func.current_timestamp()
            )
        )

    with op.batch_alter_table("planblock") as batch_op:
        for name in ("title", "start", "reason", "note"):
            batch_op.add_column(sa.Column(name, sqlmodel.sql.sqltypes.AutoString(), nullable=False, server_default=""))
        batch_op.add_column(sa.Column("completed_at", sqlmodel.sql.sqltypes.UTCDateTime(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("planblock") as batch_op:
        for name in ("completed_at", "note", "reason", "start", "title"):
            batch_op.drop_column(name)

    with op.batch_alter_table("dailyplan") as batch_op:
        batch_op.drop_column("updated_at")
