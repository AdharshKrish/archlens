"""Application configuration loaded from environment variables and .env."""

from __future__ import annotations

import re
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime settings for the ArchLens FastAPI backend."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    ARCHLENS_API_TOKEN: str = ""
    CF_ACCESS_TEAM_DOMAIN: str = ""
    CF_ACCESS_AUD: str = ""
    CORS_ORIGINS: str = "http://localhost:5173,http://127.0.0.1:5173"

    AGY_GATEWAY_URL: str = "http://127.0.0.1:8787/v1"
    AGY_GATEWAY_API_KEY: str = ""
    AGY_MODEL: str = "default"
    AGY_STREAMING: bool = False

    EMBEDDING_ENABLED: bool = False
    EMBEDDING_BASE_URL: str = "http://127.0.0.1:11434/v1"
    EMBEDDING_MODEL: str = "nomic-embed-text"

    DATA_DIR: str = "./data"
    FRONTEND_DIST_DIR: str = ""

    GITHUB_APP_ID: str = ""
    GITHUB_APP_PRIVATE_KEY_PATH: str = ""

    @property
    def cors_origins_list(self) -> list[str]:
        """Parse comma-separated CORS origins, trimming whitespace."""
        return [origin.strip() for origin in self.CORS_ORIGINS.split(",") if origin.strip()]

    @property
    def data_path(self) -> Path:
        """Resolved base directory for ArchLens runtime data."""
        return Path(self.DATA_DIR).expanduser().resolve()

    @property
    def db_path(self) -> Path:
        """SQLite database file path inside DATA_DIR."""
        return self.data_path / "archlens.db"

    @property
    def secrets_dir(self) -> Path:
        """Directory storing server-side 0600 GitHub App .pem files."""
        return self.data_path / "secrets"

    @property
    def clones_dir(self) -> Path:
        """Directory storing shallow repository clones."""
        return self.data_path / "clones"

    @property
    def frontend_dist_path(self) -> Path:
        """Resolved directory containing the built React SPA (frontend/dist)."""
        if self.FRONTEND_DIST_DIR.strip():
            return Path(self.FRONTEND_DIST_DIR).expanduser().resolve()
        return (Path(__file__).resolve().parent.parent.parent / "frontend" / "dist").resolve()

    @property
    def agy_health_url(self) -> str:
        """Derive the agy-gateway /health URL from AGY_GATEWAY_URL."""
        base = re.sub(r"/v1/?$", "", self.AGY_GATEWAY_URL.rstrip("/"))
        return f"{base}/health"


settings = Settings()
