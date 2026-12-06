"""Logs and coverage: profile timezone, log match state, mastery evidence details.

Revision ID: 0002
Revises: 0001
"""

from collections.abc import Sequence

import sqlalchemy as sa
import sqlmodel
from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

MASTERY = sa.Enum("NOT_STARTED", "INTRODUCED", "PRACTICED", "APPLIED", name="mastery")


def upgrade() -> None:
    with op.batch_alter_table("learnerprofile") as batch_op:
        batch_op.add_column(
            sa.Column("timezone", sqlmodel.sql.sqltypes.AutoString(), nullable=False, server_default="UTC")
        )

    with op.batch_alter_table("logentry") as batch_op:
        batch_op.add_column(sa.Column("matched_at", sqlmodel.sql.sqltypes.UTCDateTime(), nullable=True))
        batch_op.add_column(sa.Column("coverage_before", sa.Float(), nullable=True))
        batch_op.add_column(sa.Column("coverage_after", sa.Float(), nullable=True))

    # Existing events get the day they were created on (or their log's day).
    with op.batch_alter_table("masteryevent") as batch_op:
        batch_op.add_column(sa.Column("day", sa.Date(), nullable=True))
        batch_op.add_column(sa.Column("previous_level", MASTERY, nullable=False, server_default="NOT_STARTED"))
        batch_op.add_column(
            sa.Column("evidence_kind", sqlmodel.sql.sqltypes.AutoString(), nullable=False, server_default="")
        )
        batch_op.add_column(sa.Column("learner_confirmed", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.execute(
        "UPDATE masteryevent SET day = COALESCE("
        "(SELECT logentry.day FROM logentry WHERE logentry.id = masteryevent.log_id), date(created_at))"
    )
    with op.batch_alter_table("masteryevent") as batch_op:
        batch_op.alter_column("day", existing_type=sa.Date(), nullable=False)
        batch_op.create_index("ix_masteryevent_day", ["day"], unique=False)
        batch_op.create_index("ix_masteryevent_log_id", ["log_id"], unique=False)


def downgrade() -> None:
    with op.batch_alter_table("masteryevent") as batch_op:
        batch_op.drop_index("ix_masteryevent_log_id")
        batch_op.drop_index("ix_masteryevent_day")
        batch_op.drop_column("learner_confirmed")
        batch_op.drop_column("evidence_kind")
        batch_op.drop_column("previous_level")
        batch_op.drop_column("day")

    with op.batch_alter_table("logentry") as batch_op:
        batch_op.drop_column("coverage_after")
        batch_op.drop_column("coverage_before")
        batch_op.drop_column("matched_at")

    with op.batch_alter_table("learnerprofile") as batch_op:
        batch_op.drop_column("timezone")
