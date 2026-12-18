"""Фикстуры: отдельная тестовая БД, чистая схема перед каждым тестом."""

from __future__ import annotations

import logging
import os
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient


ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.config import Settings  # noqa: E402
from app.main import create_app  # noqa: E402
from scripts.init_db import apply_schema_and_data, ensure_database  # noqa: E402


TEST_DSN = os.environ.get(
    "TEST_DATABASE_URL",
    "postgresql://postgres:postgres@localhost:5432/anime_recommendations_test",
)

ensure_database(TEST_DSN)

logging.getLogger("httpx").setLevel(logging.WARNING)


@pytest.fixture(autouse=True)
def reset_database():
    """Возвращает БД к эталонному состоянию из db/03_data.sql перед каждым тестом."""

    apply_schema_and_data(TEST_DSN)
    yield


@pytest.fixture
def test_settings() -> Settings:
    return Settings(
        database_url=TEST_DSN,
        rate_limit_requests=100_000,
        rate_limit_window_seconds=60,
        bcrypt_rounds=4,
        environment="test",
    )


@pytest.fixture
def app(test_settings: Settings):
    return create_app(test_settings)


@pytest.fixture
def client(app):
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def auth(client):
    """Функция входа: auth("operator@anime.example") -> {"X-User-Id": ...}."""

    from tests.support import login

    return lambda email, password="User12345!": login(client, email, password)

