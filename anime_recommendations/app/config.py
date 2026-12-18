"""Настройки приложения, читаемые из окружения и файла .env."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class Settings:
    """Параметры запуска сервера.

    Значения по умолчанию рассчитаны на локальный PostgreSQL и подходят
    для демонстрации из отчёта. В тестах создаётся отдельный экземпляр
    Settings с тестовой базой и отключённым ограничением частоты запросов.
    """

    database_url: str = "postgresql://postgres:postgres@localhost:5432/anime_recommendations"
    rate_limit_requests: int = 60
    rate_limit_window_seconds: int = 60
    max_body_size: int = 1024 * 1024
    bcrypt_rounds: int = 12
    environment: str = "production"


def _read_env_file(path: Path) -> None:
    """Загружает простые пары KEY=VALUE из .env, не перетирая окружение."""

    if not path.exists():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


def _env_int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None or raw == "":
        return default
    return int(raw)


def load_settings() -> Settings:
    """Читает .env и переменные окружения. Файл .env рядом с проектом."""

    _read_env_file(PROJECT_ROOT / ".env")
    default = Settings()
    return Settings(
        database_url=os.environ.get("DATABASE_URL", default.database_url),
        rate_limit_requests=_env_int("RATE_LIMIT_REQUESTS", default.rate_limit_requests),
        rate_limit_window_seconds=_env_int(
            "RATE_LIMIT_WINDOW_SECONDS", default.rate_limit_window_seconds
        ),
        max_body_size=_env_int("MAX_BODY_SIZE", default.max_body_size),
        bcrypt_rounds=_env_int("BCRYPT_ROUNDS", default.bcrypt_rounds),
        environment=os.environ.get("APP_ENV", default.environment),
    )

