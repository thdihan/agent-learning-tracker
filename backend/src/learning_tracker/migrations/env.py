from alembic import context
from sqlmodel import SQLModel

from learning_tracker import models  # noqa: F401  (registers tables)
from learning_tracker.db import get_engine

target_metadata = SQLModel.metadata


def run_migrations() -> None:
    connectable = context.config.attributes.get("connection") or get_engine()
    with connectable.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata, render_as_batch=True)
        with context.begin_transaction():
            context.run_migrations()


run_migrations()
