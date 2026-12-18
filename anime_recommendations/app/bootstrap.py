"""Подготовка схемы и учебных данных при первом запуске на новом сервере.

Локально база разворачивается скриптом scripts/init_db.py. На хостинге
команда запуска приложения не выполняет отдельный шаг инициализации,
поэтому приложение само создаёт схему anime и загружает данные, если
таблиц ещё нет. Существующие данные не перезаписываются.
"""

from __future__ import annotations

from pathlib import Path

import psycopg

from .config import Settings


PROJECT_ROOT = Path(__file__).resolve().parent.parent
REQUIRED_TABLES = {
    "accounts",
    "studios",
    "genres",
    "anime",
    "anime_genres",
    "ratings",
    "comments",
}


def _read_sql(name: str) -> str:
    return (PROJECT_ROOT / "db" / name).read_text(encoding="utf-8")


def ensure_database_initialized(settings: Settings) -> str:
    """Создаёт схему и/или загружает seed-данные только при необходимости.

    Возвращает одно из значений: ``created``, ``seeded``, ``existing``.
    """

    with psycopg.connect(settings.database_url, autocommit=True) as connection:
        rows = connection.execute(
            "SELECT table_name FROM information_schema.tables WHERE table_schema = 'anime'"
        ).fetchall()
        tables = {row[0] for row in rows}
        if not REQUIRED_TABLES.issubset(tables):
            connection.execute(_read_sql("02_schema.sql"))
            connection.execute(_read_sql("03_data.sql"))
            return "created"

        accounts = connection.execute("SELECT COUNT(*) FROM anime.accounts").fetchone()[0]
        if accounts == 0:
            connection.execute(_read_sql("03_data.sql"))
            return "seeded"
        return "existing"

