"""Студии анимации и вычисляемый рейтинг студий."""

from __future__ import annotations

from typing import Any
from uuid import UUID

import psycopg
from fastapi import APIRouter, Depends, Request

from ..access import allow_roles, public
from ..db import get_connection
from ..deps import require_user_header
from ..errors import ApiError, validation_error
from ..schemas import (
    DeletedData,
    Envelope,
    ErrorEnvelope,
    StudioCard,
    StudioCreateRequest,
    StudioEnvelope,
    StudioListEnvelope,
    StudioUpdateRequest,
)


router = APIRouter(prefix="/api/v1/studios", tags=["Студии"])


STUDIO_LIST_SELECT = """
    SELECT s.id, s.name, s.country, s.founded_year, s.description,
           COUNT(a.id)::integer AS anime_count,
           sr.rating_average,
           COALESCE(sr.rating_count, 0) AS rating_count
    FROM anime.studios s
    LEFT JOIN anime.anime a ON a.studio_id = s.id
    LEFT JOIN anime.v_studio_ratings sr ON sr.studio_id = s.id
    GROUP BY s.id, sr.rating_average, sr.rating_count
"""


def _studio_item(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": row["id"],
        "name": row["name"],
        "country": row["country"],
        "foundedYear": row["founded_year"],
        "description": row["description"],
        "animeCount": row["anime_count"],
        "ratingAverage": row["rating_average"],
        "ratingCount": row["rating_count"],
    }


def _studio_card(conn: Any, studio_id: UUID) -> dict[str, Any] | None:
    row = conn.execute(
        """
        SELECT s.id, s.name, s.country, s.founded_year, s.description,
               (SELECT COUNT(*)::integer FROM anime.anime a WHERE a.studio_id = s.id) AS anime_count,
               sr.rating_average,
               COALESCE(sr.rating_count, 0) AS rating_count,
               ARRAY(
                   SELECT a.id FROM anime.anime a
                   WHERE a.studio_id = s.id
                   ORDER BY a.release_year, a.localized_title, a.id
               ) AS anime_ids
        FROM anime.studios s
        LEFT JOIN anime.v_studio_ratings sr ON sr.studio_id = s.id
        WHERE s.id = %s
        """,
        (studio_id,),
    ).fetchone()
    if row is None:
        return None
    item = _studio_item(row)
    item["animeIds"] = row["anime_ids"]
    return item


@router.get(
    "",
    response_model=StudioListEnvelope,
    summary="Список студий с рейтингом",
    description=(
        "Рейтинг студии вычисляется как среднее всех оценок её аниме. "
        "Список отсортирован по убыванию рейтинга, затем по названию."
    ),
)
@public
def list_studios(request: Request) -> dict:
    with get_connection(request.app.state.settings) as conn:
        rows = conn.execute(
            STUDIO_LIST_SELECT + " ORDER BY sr.rating_average DESC NULLS LAST, s.name ASC, s.id ASC"
        ).fetchall()
    return {"data": [_studio_item(row) for row in rows]}


@router.get(
    "/{studio_id}",
    response_model=StudioEnvelope,
    summary="Карточка студии",
    description="Возвращает студию, её рейтинг, количество тайтлов и animeIds её аниме.",
    responses={404: {"model": ErrorEnvelope, "description": "STUDIO_NOT_FOUND"}},
)
@public
def get_studio(studio_id: UUID, request: Request) -> dict:
    with get_connection(request.app.state.settings) as conn:
        data = _studio_card(conn, studio_id)
    if data is None:
        raise ApiError(404, "STUDIO_NOT_FOUND", "Студия анимации с указанным идентификатором не найдена")
    return {"data": data}


@router.post(
    "",
    status_code=201,
    response_model=StudioEnvelope,
    summary="Создание студии",
    description="Доступно Оператору и Администратору.",
    responses={409: {"model": ErrorEnvelope, "description": "STUDIO_ALREADY_EXISTS"}},
    dependencies=[Depends(require_user_header)],
)
@allow_roles("OPERATOR", "ADMIN")
def create_studio(payload: StudioCreateRequest, request: Request) -> dict:
    with get_connection(request.app.state.settings) as conn:
        row = conn.execute(
            """
            INSERT INTO anime.studios (name, country, founded_year, description)
            VALUES (%s, %s, %s, %s)
            ON CONFLICT (name) DO NOTHING
            RETURNING id
            """,
            (payload.name, payload.country, payload.foundedYear, payload.description),
        ).fetchone()
        if row is None:
            raise ApiError(409, "STUDIO_ALREADY_EXISTS", "Студия с таким названием уже существует")
        data = _studio_card(conn, row["id"])
    return {"data": data}


@router.patch(
    "/{studio_id}",
    response_model=StudioEnvelope,
    summary="Редактирование студии",
    description="Доступно Оператору и Администратору. Изменяются только переданные поля.",
    responses={
        404: {"model": ErrorEnvelope, "description": "STUDIO_NOT_FOUND"},
        409: {"model": ErrorEnvelope, "description": "STUDIO_ALREADY_EXISTS"},
    },
    dependencies=[Depends(require_user_header)],
)
@allow_roles("OPERATOR", "ADMIN")
def update_studio(studio_id: UUID, payload: StudioUpdateRequest, request: Request) -> dict:
    fields = payload.model_fields_set
    if not fields:
        raise validation_error("Нужно передать хотя бы одно изменяемое поле")
    for name in ("name", "country"):
        if name in fields and getattr(payload, name) is None:
            raise validation_error("Поле не может быть null", **{name: "Ожидается значение"})

    column_map = {
        "name": "name",
        "country": "country",
        "foundedYear": "founded_year",
        "description": "description",
    }
    with get_connection(request.app.state.settings) as conn:
        current = conn.execute(
            "SELECT id, name FROM anime.studios WHERE id = %s", (studio_id,)
        ).fetchone()
        if current is None:
            raise ApiError(404, "STUDIO_NOT_FOUND", "Студия анимации с указанным идентификатором не найдена")
        if "name" in fields and payload.name != current["name"]:
            exists = conn.execute(
                "SELECT id FROM anime.studios WHERE name = %s AND id <> %s",
                (payload.name, studio_id),
            ).fetchone()
            if exists:
                raise ApiError(409, "STUDIO_ALREADY_EXISTS", "Студия с таким названием уже существует")
        assignments = [f"{column_map[name]} = %s" for name in fields]
        params = [getattr(payload, name) for name in fields]
        params.append(studio_id)
        try:
            conn.execute(
                f"UPDATE anime.studios SET {', '.join(assignments)} WHERE id = %s", params
            )
        except psycopg.errors.UniqueViolation as exc:  # уникальность имени при гонке
            raise ApiError(409, "STUDIO_ALREADY_EXISTS", "Студия с таким названием уже существует") from exc
        data = _studio_card(conn, studio_id)
    return {"data": data}


@router.delete(
    "/{studio_id}",
    response_model=Envelope[DeletedData],
    summary="Удаление студии",
    description="Доступно только Администратору и только если у студии нет аниме.",
    responses={
        404: {"model": ErrorEnvelope, "description": "STUDIO_NOT_FOUND"},
        409: {"model": ErrorEnvelope, "description": "STUDIO_HAS_ANIME"},
    },
    dependencies=[Depends(require_user_header)],
)
@allow_roles("ADMIN")
def delete_studio(studio_id: UUID, request: Request) -> dict:
    with get_connection(request.app.state.settings) as conn:
        exists = conn.execute("SELECT id FROM anime.studios WHERE id = %s", (studio_id,)).fetchone()
        if exists is None:
            raise ApiError(404, "STUDIO_NOT_FOUND", "Студия анимации с указанным идентификатором не найдена")
        anime_count = conn.execute(
            "SELECT COUNT(*) AS amount FROM anime.anime WHERE studio_id = %s", (studio_id,)
        ).fetchone()["amount"]
        if anime_count:
            raise ApiError(
                409,
                "STUDIO_HAS_ANIME",
                "Невозможно удалить студию, к которой привязаны тайтлы",
                [{"field": "studioId", "message": "У студии есть аниме"}],
            )
        conn.execute("DELETE FROM anime.studios WHERE id = %s", (studio_id,))
    return {"data": {"id": studio_id, "deleted": True}}
