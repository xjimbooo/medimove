"""Settings from the environment, with the repo-root .env loaded for local development."""

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

REPO_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(REPO_ROOT / ".env")


def _origins() -> list[str]:
    raw = os.getenv("CORS_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000")
    return [o.strip() for o in raw.split(",") if o.strip()]


@dataclass(frozen=True)
class Settings:
    version: str = "0.1.0"
    database_url: str = field(default_factory=lambda: os.environ["DATABASE_URL"])
    cors_origins: list[str] = field(default_factory=_origins)
    # Days before expiry at which stock is flagged as "expiring".
    expiring_days: int = 30


settings = Settings()
