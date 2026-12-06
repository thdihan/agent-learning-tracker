"""Topic depth: concepts to understand, outcomes and how to proceed.

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-06 16:59:57.267658
"""

from collections.abc import Sequence

import sqlalchemy as sa
import sqlmodel
from alembic import op


revision: str = "0008"
down_revision: str | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("topic", schema=None) as batch_op:
        batch_op.add_column(sa.Column("concepts", sa.JSON(), server_default="[]", nullable=False))
        batch_op.add_column(sa.Column("outcomes", sa.JSON(), server_default="[]", nullable=False))
        batch_op.add_column(sa.Column("approach", sqlmodel.sql.sqltypes.AutoString(), server_default="", nullable=False))


def downgrade() -> None:
    with op.batch_alter_table("topic", schema=None) as batch_op:
        batch_op.drop_column("approach")
        batch_op.drop_column("outcomes")
        batch_op.drop_column("concepts")
