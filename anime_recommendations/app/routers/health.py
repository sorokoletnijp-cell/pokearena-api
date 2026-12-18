"""Служебная проверка состояния сервера и базы данных."""

from __future__ import annotations

from fastapi import APIRouter, Request

from ..access import public
from ..db import get_connection
from ..schemas import HealthEnvelope


router = APIRouter(tags=["Служебные"])


@router.get(
    "/health",
    response_model=HealthEnvelope,
    summary="Проверка состояния сервера",
    description=(
        "Проверяет доступность PostgreSQL и возвращает версию СУБД и количество "
        "записей в основных таблицах. Используется для мониторинга развёрнутого стенда."
    ),
)
@public
def health(request: Request) -> dict:
    with get_connection(request.app.state.settings) as conn:
        row = conn.execute(
            """
            SELECT current_database() AS database,
                   current_setting('server_version') AS postgres_version,
                   (SELECT COUNT(*)::integer FROM anime.accounts) AS accounts,
                   (SELECT COUNT(*)::integer FROM anime.anime) AS anime,
                   (SELECT COUNT(*)::integer FROM anime.studios) AS studios,
                   (SELECT COUNT(*)::integer FROM anime.ratings) AS ratings,
                   (SELECT COUNT(*)::integer FROM anime.comments) AS comments
            """
        ).fetchone()
    return {
        "data": {
            "status": "ok",
            "database": row["database"],
            "postgresVersion": row["postgres_version"],
            "accounts": row["accounts"],
            "anime": row["anime"],
            "studios": row["studios"],
            "ratings": row["ratings"],
            "comments": row["comments"],
        }
    }

