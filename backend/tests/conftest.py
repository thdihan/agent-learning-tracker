from collections.abc import Iterator
from pathlib import Path

import pytest

from learning_tracker import config, db


@pytest.fixture(autouse=True)
def isolated_data_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """Every test gets its own data folder (SQLite file + notes repo)."""
    monkeypatch.setenv("LT_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.delenv("LT_API_TOKEN", raising=False)
    # Older fixtures use big topics to test coverage maths; topic size has its own tests at the 2 h default.
    monkeypatch.setenv("LT_MAX_TOPIC_HOURS", "12")
    config.get_settings.cache_clear()
    db.get_engine.cache_clear()
    from learning_tracker.migrate import upgrade_to_head

    upgrade_to_head()
    yield tmp_path / "data"
    db.get_engine().dispose()
    config.get_settings.cache_clear()
    db.get_engine.cache_clear()
