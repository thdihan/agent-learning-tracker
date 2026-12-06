"""Run Alembic migrations programmatically (on startup and from the CLI)."""

from pathlib import Path

from alembic import command
from alembic.config import Config

from .config import get_settings

MIGRATIONS_DIR = Path(__file__).parent / "migrations"


def alembic_config() -> Config:
    cfg = Config()
    cfg.set_main_option("script_location", str(MIGRATIONS_DIR))
    cfg.set_main_option("sqlalchemy.url", get_settings().db_url)
    return cfg


def upgrade_to_head() -> None:
    get_settings().data_dir.mkdir(parents=True, exist_ok=True)
    command.upgrade(alembic_config(), "head")


def autogenerate(message: str) -> None:
    """Developer helper: create a new migration from model changes."""
    command.revision(alembic_config(), message=message, autogenerate=True)
