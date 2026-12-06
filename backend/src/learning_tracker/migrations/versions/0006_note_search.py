"""Note search: a copy of each sheet's text with an FTS5 index.

Revision ID: 0006
Revises: 0005
"""

from collections.abc import Sequence

import sqlalchemy as sa
import sqlmodel
from alembic import op

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("notesheet") as batch_op:
        batch_op.add_column(sa.Column("body", sqlmodel.sql.sqltypes.AutoString(), nullable=False, server_default=""))
        batch_op.add_column(sa.Column("words", sa.Integer(), nullable=False, server_default="0"))

    op.execute(
        "CREATE VIRTUAL TABLE notesheet_fts USING fts5("
        "title, body, content='notesheet', content_rowid='id', tokenize='porter unicode61')"
    )
    op.execute(
        "CREATE TRIGGER notesheet_ai AFTER INSERT ON notesheet BEGIN "
        "INSERT INTO notesheet_fts(rowid, title, body) VALUES (new.id, new.title, new.body); END"
    )
    op.execute(
        "CREATE TRIGGER notesheet_ad AFTER DELETE ON notesheet BEGIN "
        "INSERT INTO notesheet_fts(notesheet_fts, rowid, title, body) VALUES ('delete', old.id, old.title, old.body); END"
    )
    op.execute(
        "CREATE TRIGGER notesheet_au AFTER UPDATE ON notesheet BEGIN "
        "INSERT INTO notesheet_fts(notesheet_fts, rowid, title, body) VALUES ('delete', old.id, old.title, old.body); "
        "INSERT INTO notesheet_fts(rowid, title, body) VALUES (new.id, new.title, new.body); END"
    )


def downgrade() -> None:
    for trigger in ("notesheet_au", "notesheet_ad", "notesheet_ai"):
        op.execute(f"DROP TRIGGER IF EXISTS {trigger}")
    op.execute("DROP TABLE IF EXISTS notesheet_fts")
    with op.batch_alter_table("notesheet") as batch_op:
        batch_op.drop_column("words")
        batch_op.drop_column("body")
