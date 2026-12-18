"""Развёртывание БД: создание базы, схемы и загрузка учебных данных.

Запуск:  python scripts/init_db.py
Параметры берутся из DATABASE_URL / .env. Для тестов используется
функция apply_schema_and_data с тестовым DSN.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import psycopg
from psycopg import conninfo, sql


ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.config import load_settings  # noqa: E402


def _script(name: str) -> str:
    return (ROOT / "db" / name).read_text(encoding="utf-8")


def ensure_database(dsn: str) -> None:
    """Создаёт базу из DSN, если её ещё нет (подключаясь к postgres)."""

    params = conninfo.conninfo_to_dict(dsn)
    dbname = params.get("dbname") or "anime_recommendations"
    maintenance = dict(params)
    maintenance["dbname"] = "postgres"
    with psycopg.connect(**maintenance, autocommit=True) as connection:
        exists = connection.execute(
            "SELECT 1 FROM pg_database WHERE datname = %s", (dbname,)
        ).fetchone()
        if not exists:
            connection.execute(
                sql.SQL("CREATE DATABASE {} WITH ENCODING 'UTF8' TEMPLATE template0").format(
                    sql.Identifier(dbname)
                )
            )


def apply_schema_and_data(dsn: str, with_data: bool = True) -> None:
    """Пересоздаёт схему anime и (необязательно) загружает учебные данные."""

    with psycopg.connect(dsn, autocommit=True) as connection:
        connection.execute(_script("02_schema.sql"))
        if with_data:
            connection.execute(_script("03_data.sql"))


def init_database(dsn: str, with_data: bool = True) -> None:
    ensure_database(dsn)
    apply_schema_and_data(dsn, with_data=with_data)


def main() -> int:
    parser = argparse.ArgumentParser(description="Развертывание базы данных сервиса аниме")
    parser.add_argument("--dsn", help="Строка подключения; по умолчанию DATABASE_URL из .env")
    parser.add_argument("--no-data", action="store_true", help="Не загружать учебные данные")
    args = parser.parse_args()
    dsn = args.dsn or load_settings().database_url
    try:
        init_database(dsn, with_data=not args.no_data)
    except psycopg.Error as exc:
        print(f"Ошибка развертывания БД: {exc}", file=sys.stderr)
        return 1
    print("База данных создана, схема anime пересоздана, учебные данные загружены.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

