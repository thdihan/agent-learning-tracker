"""Plan block detail: learning steps and sources per block.

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-07 16:55:33.788195
"""

from collections.abc import Sequence

import sqlalchemy as sa
import sqlmodel
from alembic import op


revision: str = "0009"
down_revision: str | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("planblock", schema=None) as batch_op:
        batch_op.add_column(sa.Column("steps", sa.JSON(), server_default="[]", nullable=False))
        batch_op.add_column(sa.Column("sources", sa.JSON(), server_default="[]", nullable=False))


def downgrade() -> None:
    with op.batch_alter_table("planblock", schema=None) as batch_op:
        batch_op.drop_column("sources")
        batch_op.drop_column("steps")
