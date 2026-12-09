"""Tests run against TEST_DATABASE_URL (never the dev database): migrated, then seeded once."""

import os
from pathlib import Path

import pytest
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[2] / ".env")
TEST_URL = os.environ["TEST_DATABASE_URL"]
# Point the app at the test database before anything imports app.config.
os.environ["DATABASE_URL"] = TEST_URL
os.environ["MIGRATE_DATABASE_URL"] = TEST_URL


@pytest.fixture(scope="session", autouse=True)
def database():
    from alembic import command
    from alembic.config import Config

    cfg = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    command.downgrade(cfg, "base")
    command.upgrade(cfg, "head")

    from app import seed
    from app.db import SessionLocal

    with SessionLocal() as s:
        seed.run(s)
    yield


@pytest.fixture(scope="module")
def reseed():
    """For test modules that commit changes: start from (and leave) the seeded state."""
    from app import seed
    from app.db import SessionLocal

    with SessionLocal() as s:
        seed.run(s)
    yield
    with SessionLocal() as s:
        seed.run(s)


@pytest.fixture()
def session():
    """A session whose changes are rolled back after the test."""
    from app.db import SessionLocal

    with SessionLocal() as s:
        yield s
        s.rollback()


@pytest.fixture()
def client():
    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app) as c:
        yield c
