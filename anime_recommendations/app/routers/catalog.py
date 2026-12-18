"""Справочники каталога."""

from __future__ import annotations

from fastapi import APIRouter, Request

from ..access import public
from ..db import get_connection
from ..schemas import DictionariesEnvelope


router = APIRouter(prefix="/api/v1", tags=["Справочники"])


@router.get(
    "/dictionaries",
    response_model=DictionariesEnvelope,
    summary="Справочники каталога",
    description=(
        "Возвращает жанры, типы аниме, сезоны, статусы выхода и возрастные рейтинги. "
        "Доступно всем ролям, включая Гостя."
    ),
)
@public
def dictionaries(request: Request) -> dict:
    with get_connection(request.app.state.settings) as conn:
        rows = conn.execute("SELECT code, title FROM anime.genres ORDER BY code").fetchall()
    return {
        "data": {
            "genres": [{"code": row["code"], "title": row["title"]} for row in rows],
            "types": ["TV", "MOVIE", "OVA"],
            "seasons": ["WINTER", "SPRING", "SUMMER", "FALL"],
            "releaseStatuses": ["ONGOING", "COMPLETED"],
            "ageRatings": ["G", "PG", "PG_13", "R_17", "R_PLUS"],
        }
    }

