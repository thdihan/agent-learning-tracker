"""Resources: word count, error, searchable chunks with an FTS5 index.

Revision ID: 0005
Revises: 0004
"""

from collections.abc import Sequence

import sqlalchemy as sa
import sqlmodel
from alembic import op

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("resource") as batch_op:
        batch_op.add_column(sa.Column("words", sa.Integer(), nullable=False, server_default="0"))
        batch_op.add_column(sa.Column("error", sqlmodel.sql.sqltypes.AutoString(), nullable=False, server_default=""))

    op.create_table(
        "resourcechunk",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("resource_id", sa.Integer(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("section", sa.Integer(), nullable=False),
        sa.Column("heading", sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column("text", sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.ForeignKeyConstraint(["resource_id"], ["resource.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    with op.batch_alter_table("resourcechunk") as batch_op:
        batch_op.create_index("ix_resourcechunk_resource_id", ["resource_id"], unique=False)

    # Full-text index over chunks, kept in sync by triggers (external-content FTS5 table).
    op.execute(
        "CREATE VIRTUAL TABLE resourcechunk_fts USING fts5("
        "heading, text, content='resourcechunk', content_rowid='id', tokenize='porter unicode61')"
    )
    op.execute(
        "CREATE TRIGGER resourcechunk_ai AFTER INSERT ON resourcechunk BEGIN "
        "INSERT INTO resourcechunk_fts(rowid, heading, text) VALUES (new.id, new.heading, new.text); END"
    )
    op.execute(
        "CREATE TRIGGER resourcechunk_ad AFTER DELETE ON resourcechunk BEGIN "
        "INSERT INTO resourcechunk_fts(resourcechunk_fts, rowid, heading, text) "
        "VALUES ('delete', old.id, old.heading, old.text); END"
    )
    op.execute(
        "CREATE TRIGGER resourcechunk_au AFTER UPDATE ON resourcechunk BEGIN "
        "INSERT INTO resourcechunk_fts(resourcechunk_fts, rowid, heading, text) "
        "VALUES ('delete', old.id, old.heading, old.text); "
        "INSERT INTO resourcechunk_fts(rowid, heading, text) VALUES (new.id, new.heading, new.text); END"
    )


def downgrade() -> None:
    for trigger in ("resourcechunk_au", "resourcechunk_ad", "resourcechunk_ai"):
        op.execute(f"DROP TRIGGER IF EXISTS {trigger}")
    op.execute("DROP TABLE IF EXISTS resourcechunk_fts")
    with op.batch_alter_table("resourcechunk") as batch_op:
        batch_op.drop_index("ix_resourcechunk_resource_id")
    op.drop_table("resourcechunk")
    with op.batch_alter_table("resource") as batch_op:
        batch_op.drop_column("error")
        batch_op.drop_column("words")
