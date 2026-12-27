"""Typed application settings, read once from environment variables.

Settings never read a .env file themselves: `just` and Docker Compose load `.env` into the
environment, and production injects real environment variables. One source, no surprises.
"""

from enum import StrEnum
from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Environment(StrEnum):
    DEV = "dev"
    TEST = "test"
    PROD = "prod"


class Settings(BaseSettings):
    """Every runtime knob. Keep `.env.example` in sync with this class."""

    model_config = SettingsConfigDict(extra="ignore", frozen=True)

    env: Environment = Environment.DEV
    log_level: str = "INFO"
    # Commit the running image was built from; set at docker build time.
    git_sha: str = "local"
    # Holds imdb.db (the title index) and raw downloads; a mounted volume in production.
    data_dir: Path = Path("data")
    # Claude model for the vision recognizer (evaluation only, for now).
    vision_model: str = "claude-opus-5-5"
    # Claude Code config folder of the account `claude -p` runs on (evaluation only), e.g.
    # ~/.claude-w for a second subscription. Unset: the CLI's default sign-in.
    vision_claude_config_dir: Path | None = None
    # Recognition lab (photos, labels, experiment runs), outside git and shared by every
    # checkout; dev and evaluation only. Unset: lab/ in the checkout (kibitz.evaluation.lab).
    lab_dir: Path | None = None

    @field_validator("lab_dir", "vision_claude_config_dir", mode="before")
    @classmethod
    def _blank_is_unset(cls, value: object) -> object:
        return None if isinstance(value, str) and not value.strip() else value

    @property
    def is_prod(self) -> bool:
        return self.env is Environment.PROD

    @property
    def imdb_db_path(self) -> Path:
        return self.data_dir / "imdb.db"
