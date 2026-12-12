"""Runtime settings, read from environment variables prefixed with ``LT_``."""

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal, cast

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="LT_", env_file=".env", extra="ignore")

    data_dir: Path = Path("./data")
    """Holds ``app.db`` and the ``notes/`` git repo. Copy this folder to move hosts."""

    host: str = "127.0.0.1"
    port: int = 8765

    auth: Literal["accounts", "off"] = "accounts"
    """"accounts": people register and sign in, and each has their own data. "off": no accounts, one
    shared tracker (optionally guarded by api_token), as before accounts existed."""

    registration: Literal["open", "closed"] = "open"
    """With accounts: "closed" lets only the first person register (the owner); add others with the CLI."""

    api_token: str | None = None
    """With auth "off": every /api and /mcp request must send ``Authorization: Bearer <token>``. With
    accounts: it still works for agents, acting as the owner (the first account)."""

    session_days: int = 30
    """How long a dashboard sign-in lasts."""

    smtp_host: str | None = None
    """Mail server for password-reset codes, e.g. smtp.gmail.com. Unset: codes go to the server log."""

    smtp_port: int = 587
    smtp_security: Literal["starttls", "ssl", "none"] = "starttls"
    """starttls on port 587, ssl on 465."""

    smtp_user: str | None = None
    smtp_password: str | None = None
    """For Gmail and most providers with two-step sign-in, an app password, not your account password."""

    smtp_from: str | None = None
    """The sender, e.g. "Learning Tracker <you@gmail.com>". Defaults to smtp_user."""

    static_dir: Path | None = None
    """Built dashboard (frontend/dist). Served at / when present."""

    allowed_hosts: list[str] = ["127.0.0.1:*", "localhost:*", "[::1]:*"]
    """Host headers the MCP endpoint accepts (DNS-rebinding protection)."""

    allow_private_urls: bool = False
    """Let the agent ingest URLs on private or loopback addresses (off: blocks requests into your network)."""

    max_resource_mb: int = 50
    """Largest file or download the ingester accepts."""

    max_topic_hours: float = 2.0
    """Largest topic without subtopics, in hours. Small enough that one topic fits one day's plan;
    bigger subjects become a parent topic with subtopics."""

    llm_base_url: str | None = None
    """An OpenAI-compatible API (e.g. FreeLLMAPI at http://127.0.0.1:31415/v1). Enables "Plan with AI"."""

    llm_api_key: str | None = None
    """Sent as ``Authorization: Bearer <key>`` to llm_base_url. Keep it in .env, never in git."""

    llm_model: str = "auto"
    """The model name to request; FreeLLMAPI's ``auto`` picks from its fallback chain."""

    llm_timeout: float = 180.0
    """Seconds to wait for one model reply."""

    skill_dir: Path = Path(__file__).resolve().parents[3] / "skills" / "learning-tracker"
    """The agent skill (SKILL.md and references), served to MCP clients and as a zip download."""

    @property
    def inbox_dir(self) -> Path:
        """Drop PDFs, EPUBs, Markdown or text files here, then ask the agent to ingest them."""
        return self.data_dir / "inbox"

    @property
    def db_path(self) -> Path:
        return self.data_dir / "app.db"

    @property
    def notes_dir(self) -> Path:
        return self.data_dir / "notes"

    @property
    def db_url(self) -> str:
        return f"sqlite:///{self.db_path}"


@lru_cache
def base_settings() -> Settings:
    """The server's settings, with the data folder as configured (the owner's space)."""
    return Settings()


# The data folder of the account a request or command works for; None means the configured one.
_space: ContextVar[Path | None] = ContextVar("lt_space", default=None)


@lru_cache
def _settings_for(data_dir: str) -> Settings:
    return base_settings().model_copy(update={"data_dir": Path(data_dir)})


class _SettingsGetter:
    """``get_settings()``: the settings of the current data space. Everything that touches data (the
    database, notes, inbox) goes through it, so switching the space switches the account."""

    def __call__(self) -> Settings:
        space = _space.get()
        base = base_settings()
        return base if space is None or space == base.data_dir else _settings_for(str(space))

    def cache_clear(self) -> None:
        base_settings.cache_clear()
        _settings_for.cache_clear()


get_settings = _SettingsGetter()


@contextmanager
def data_space(data_dir: Path | None) -> Iterator[None]:
    """Work in another data folder (an account's space) for the duration of the block."""
    token = _space.set(data_dir)
    try:
        yield
    finally:
        _space.reset(token)


class _CurrentSettings:
    """Reads every attribute from ``get_settings()`` at the moment it is used, so code that keeps a
    settings object (the MCP server, the routers) still follows the account of each request."""

    def __getattr__(self, name: str) -> Any:
        return getattr(get_settings(), name)


current_settings: Settings = cast(Settings, _CurrentSettings())
