"""Settings from the environment, with the repo-root .env loaded for local development."""

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

REPO_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(REPO_ROOT / ".env")


def database(url: str) -> tuple[str, dict]:
    """A hosted Postgres URL (e.g. Neon's "postgresql://...?sslmode=require") made usable with the pg8000
    driver: pg8000 takes TLS as a connect argument, not as a URL parameter."""
    from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            url = "postgresql+pg8000://" + url[len(prefix):]
    parts = urlsplit(url)
    query = dict(parse_qsl(parts.query))
    ssl = query.pop("sslmode", "disable") in ("require", "verify-ca", "verify-full")
    query.pop("channel_binding", None)
    url = urlunsplit(parts._replace(query=urlencode(query)))
    return url, ({"ssl_context": True} if ssl else {})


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
