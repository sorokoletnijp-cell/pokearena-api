"""Подключение к PostgreSQL и получение текущей учётной записи."""

from __future__ import annotations

from contextlib import contextmanager
from typing import Any, Iterator

import psycopg
from psycopg.rows import dict_row

from .config import Settings
from .errors import ApiError


ACCOUNT_COLUMNS = """
    id, email, nickname, full_name, role, email_confirmed, is_logged_in, created_at
"""


@contextmanager
def get_connection(settings: Settings) -> Iterator[psycopg.Connection[Any]]:
    """Открывает соединение на одну операцию и управляет транзакцией."""

    try:
        connection = psycopg.connect(settings.database_url, row_factory=dict_row)
    except psycopg.Error as exc:  # сервер недоступен, неверные параметры подключения и т. п.
        raise ApiError(503, "DATABASE_UNAVAILABLE", "База данных недоступна") from exc
    try:
        with connection:
            yield connection
    except ApiError:
        raise
    except psycopg.OperationalError as exc:
        raise ApiError(503, "DATABASE_UNAVAILABLE", "База данных недоступна") from exc
    finally:
        connection.close()


def fetch_account(connection: psycopg.Connection[Any], account_id: Any) -> dict[str, Any] | None:
    row = connection.execute(
        f"SELECT {ACCOUNT_COLUMNS} FROM anime.accounts WHERE id = %s",
        (account_id,),
    ).fetchone()
    return dict(row) if row else None

