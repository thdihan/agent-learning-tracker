from alembic import context
from sqlmodel import SQLModel

from learning_tracker import models  # noqa: F401  (registers tables)
from learning_tracker.db import get_engine

target_metadata = SQLModel.metadata


def include_object(obj: object, name: str | None, type_: str, reflected: bool, compare_to: object) -> bool:
    """The FTS5 search indexes and their shadow tables are managed by hand in migrations."""
    return not (type_ == "table" and name is not None and name.startswith(("resourcechunk_fts", "notesheet_fts")))


def run_migrations() -> None:
    connectable = context.config.attributes.get("connection") or get_engine()
    with connectable.connect() as connection:
        # SQLite batch migrations rebuild a table by copying it and dropping the original, which
        # fails while other tables reference it and foreign keys are enforced. Turn enforcement
        # off for the migration (the pragma only works outside a transaction), check afterwards.
        connection.exec_driver_sql("PRAGMA foreign_keys=OFF")
        connection.commit()
        try:
            context.configure(
                connection=connection,
                target_metadata=target_metadata,
                render_as_batch=True,
                include_object=include_object,
            )
            with context.begin_transaction():
                context.run_migrations()
            connection.commit()
            broken = connection.exec_driver_sql("PRAGMA foreign_key_check").fetchall()
            if broken:
                raise RuntimeError(f"Migration left rows with broken foreign keys: {broken[:5]}")
        finally:
            connection.rollback()
            connection.exec_driver_sql("PRAGMA foreign_keys=ON")
            connection.commit()


run_migrations()
