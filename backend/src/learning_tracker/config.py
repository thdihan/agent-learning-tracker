"""Runtime settings, read from environment variables prefixed with ``LT_``."""

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="LT_", env_file=".env", extra="ignore")

    data_dir: Path = Path("./data")
    """Holds ``app.db`` and the ``notes/`` git repo. Copy this folder to move hosts."""

    host: str = "127.0.0.1"
    port: int = 8765

    api_token: str | None = None
    """When set, every /api and /mcp request must send ``Authorization: Bearer <token>``."""

    static_dir: Path | None = None
    """Built dashboard (frontend/dist). Served at / when present."""

    allowed_hosts: list[str] = ["127.0.0.1:*", "localhost:*", "[::1]:*"]
    """Host headers the MCP endpoint accepts (DNS-rebinding protection)."""

    allow_private_urls: bool = False
    """Let the agent ingest URLs on private or loopback addresses (off: blocks requests into your network)."""

    max_resource_mb: int = 50
    """Largest file or download the ingester accepts."""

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
def get_settings() -> Settings:
    return Settings()
