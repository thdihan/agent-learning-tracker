"""SQLite engine (WAL mode) and session helpers."""

import threading
from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import event
from sqlalchemy.engine import Engine
from sqlmodel import Session, create_engine

from .config import get_settings


def make_engine(url: str) -> Engine:
    engine = create_engine(url, connect_args={"check_same_thread": False})

    @event.listens_for(engine, "connect")
    def _sqlite_pragmas(dbapi_conn, _record):  # type: ignore[no-untyped-def]
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA journal_mode=WAL")
        cur.execute("PRAGMA foreign_keys=ON")
        cur.execute("PRAGMA busy_timeout=5000")
        cur.close()

    return engine


class _EngineGetter:
    """``get_engine()``: the engine of the current data space (one SQLite file per account)."""

    def __init__(self) -> None:
        self._engines: dict[str, Engine] = {}
        self._lock = threading.Lock()

    def __call__(self) -> Engine:
        settings = get_settings()
        url = settings.db_url
        with self._lock:
            engine = self._engines.get(url)
            if engine is None:
                settings.data_dir.mkdir(parents=True, exist_ok=True)
                engine = self._engines[url] = make_engine(url)
            return engine

    def cache_clear(self) -> None:
        """Forget (and close) every engine; used by tests."""
        with self._lock:
            for engine in self._engines.values():
                engine.dispose()
            self._engines.clear()


get_engine = _EngineGetter()


@contextmanager
def session_scope() -> Iterator[Session]:
    """A session that commits on success and rolls back on error."""
    with Session(get_engine()) as session:
        try:
            yield session
            session.commit()
        except Exception:
            session.rollback()
            raise
