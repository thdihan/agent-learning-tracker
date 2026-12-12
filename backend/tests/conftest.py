from collections.abc import Iterator
from pathlib import Path

import pytest

from learning_tracker import auth, config, db


@pytest.fixture(autouse=True)
def isolated_data_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """Every test gets its own data folder (SQLite file + notes repo)."""
    monkeypatch.setenv("LT_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.delenv("LT_API_TOKEN", raising=False)
    # One shared tracker, as before accounts; test_auth.py turns accounts on.
    monkeypatch.setenv("LT_AUTH", "off")
    for name in ("LT_SMTP_HOST", "LT_REGISTRATION"):
        monkeypatch.delenv(name, raising=False)
    # Older fixtures use big topics to test coverage maths; topic size has its own tests at the 2 h default.
    monkeypatch.setenv("LT_MAX_TOPIC_HOURS", "12")
    config.get_settings.cache_clear()
    db.get_engine.cache_clear()
    auth.reset_engines()
    from learning_tracker.migrate import upgrade_to_head

    upgrade_to_head()
    yield tmp_path / "data"
    db.get_engine.cache_clear()
    auth.reset_engines()
    config.get_settings.cache_clear()
