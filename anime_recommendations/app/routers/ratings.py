"""Оценки аниме и автоматический пересчёт рейтинга студии."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Request

from ..access import allow_roles
from ..db import get_connection
from ..deps import current_account, require_user_header
from ..errors import ApiError
from ..schemas import (
    Envelope,
    ErrorEnvelope,
    RatingDeleteData,
    RatingPutData,
    RatingPutRequest,
)
from .common import rating_stats


router = APIRouter(prefix="/api/v1/anime", tags=["Оценки"])


def _ensure_anime(conn, anime_id: UUID) -> None:
    row = conn.execute("SELECT id FROM anime.anime WHERE id = %s", (anime_id,)).fetchone()
    if row is None:
        raise ApiError(404, "ANIME_NOT_FOUND", "Аниме с указанным ID не найдено")


@router.put(
    "/{anime_id}/rating",
    response_model=Envelope[RatingPutData],
    summary="Поставить или изменить оценку аниме",
    description=(
        "Доступно только Пользователю. Повторный вызов обновляет оценку по паре "
        "(anime_id, account_id). После сохранения пересчитываются рейтинг аниме и студии."
    ),
    responses={
        400: {"model": ErrorEnvelope, "description": "VALIDATION_ERROR"},
        404: {"model": ErrorEnvelope, "description": "ANIME_NOT_FOUND"},
    },
    dependencies=[Depends(require_user_header)],
)
@allow_roles("USER")
def put_rating(anime_id: UUID, payload: RatingPutRequest, request: Request) -> dict:
    account = current_account(request)
    with get_connection(request.app.state.settings) as conn:
        _ensure_anime(conn, anime_id)
        saved = conn.execute(
            """
            INSERT INTO anime.ratings (anime_id, account_id, value)
            VALUES (%s, %s, %s)
            ON CONFLICT (anime_id, account_id)
            DO UPDATE SET value = EXCLUDED.value
            RETURNING value
            """,
            (anime_id, account["id"], payload.value),
        ).fetchone()
        stats = rating_stats(conn, anime_id)
    return {
        "data": {
            "animeId": anime_id,
            "value": saved["value"],
            "ratingAverage": stats["rating_average"],
            "ratingCount": stats["rating_count"],
            "studioRatingAverage": stats["studio_rating_average"],
            "studioRatingCount": stats["studio_rating_count"],
        }
    }


@router.delete(
    "/{anime_id}/rating",
    response_model=Envelope[RatingDeleteData],
    summary="Удалить свою оценку аниме",
    description=(
        "Доступно только Пользователю. Если оценки нет — 404 RATING_NOT_FOUND. "
        "После удаления пересчитываются рейтинг аниме и студии."
    ),
    responses={
        404: {"model": ErrorEnvelope, "description": "ANIME_NOT_FOUND или RATING_NOT_FOUND"},
    },
    dependencies=[Depends(require_user_header)],
)
@allow_roles("USER")
def delete_rating(anime_id: UUID, request: Request) -> dict:
    account = current_account(request)
    with get_connection(request.app.state.settings) as conn:
        _ensure_anime(conn, anime_id)
        deleted = conn.execute(
            "DELETE FROM anime.ratings WHERE anime_id = %s AND account_id = %s RETURNING id",
            (anime_id, account["id"]),
        ).fetchone()
        if deleted is None:
            raise ApiError(404, "RATING_NOT_FOUND", "У пользователя нет оценки этого аниме")
        stats = rating_stats(conn, anime_id)
    return {
        "data": {
            "animeId": anime_id,
            "deleted": True,
            "ratingAverage": stats["rating_average"],
            "ratingCount": stats["rating_count"],
            "studioRatingAverage": stats["studio_rating_average"],
            "studioRatingCount": stats["studio_rating_count"],
        }
    }

