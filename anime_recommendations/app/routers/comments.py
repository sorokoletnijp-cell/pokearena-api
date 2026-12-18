"""Комментарии пользователей к аниме."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request

from ..access import allow_roles, public
from ..db import get_connection
from ..deps import current_account, optional_account, optional_user_header, require_user_header
from ..errors import ApiError
from ..schemas import (
    CommentCreateRequest,
    CommentData,
    CommentDeleteData,
    CommentEnvelope,
    CommentListEnvelope,
    CommentUpdateRequest,
    Envelope,
    ErrorEnvelope,
)


router = APIRouter(prefix="/api/v1", tags=["Комментарии"])


COMMENT_SELECT = """
    SELECT c.id, c.anime_id, c.account_id, acc.nickname, c.body, c.created_at, c.updated_at
    FROM anime.comments c
    JOIN anime.accounts acc ON acc.id = c.account_id
"""


def _comment_payload(row: dict[str, Any], account: dict[str, Any] | None) -> dict[str, Any]:
    return {
        "id": row["id"],
        "animeId": row["anime_id"],
        "accountId": row["account_id"],
        "nickname": row["nickname"],
        "body": row["body"],
        "createdAt": row["created_at"],
        "updatedAt": row["updated_at"],
        "isOwn": bool(account and account["id"] == row["account_id"]),
    }


def _ensure_anime(conn: Any, anime_id: UUID) -> None:
    if conn.execute("SELECT id FROM anime.anime WHERE id = %s", (anime_id,)).fetchone() is None:
        raise ApiError(404, "ANIME_NOT_FOUND", "Аниме с указанным ID не найдено")


def _comment_row(conn: Any, comment_id: UUID) -> dict[str, Any] | None:
    return conn.execute(COMMENT_SELECT + " WHERE c.id = %s", (comment_id,)).fetchone()


@router.get(
    "/anime/{anime_id}/comments",
    response_model=CommentListEnvelope,
    summary="Список комментариев к аниме",
    description=(
        "Доступно всем ролям. Сортировка createdAt_desc (по умолчанию) или createdAt_asc. "
        "Поле isOwn истинно, если комментарий оставлен текущей учётной записью."
    ),
    responses={404: {"model": ErrorEnvelope, "description": "ANIME_NOT_FOUND"}},
    dependencies=[Depends(optional_user_header)],
)
@public
def list_comments(
    anime_id: UUID,
    request: Request,
    sort_by: str = Query(default="createdAt_desc", alias="sortBy"),
) -> dict:
    if sort_by not in {"createdAt_desc", "createdAt_asc"}:
        raise ApiError(
            400,
            "INVALID_SORT_OPTION",
            "Значение sortBy вне списка допустимых",
            [{"field": "sortBy", "message": "Допустимо: createdAt_desc, createdAt_asc"}],
        )
    order = "DESC" if sort_by == "createdAt_desc" else "ASC"
    account = optional_account(request)
    with get_connection(request.app.state.settings) as conn:
        _ensure_anime(conn, anime_id)
        rows = conn.execute(
            COMMENT_SELECT + f" WHERE c.anime_id = %s ORDER BY c.created_at {order}, c.id {order}",
            (anime_id,),
        ).fetchall()
    return {"data": [_comment_payload(row, account) for row in rows]}


@router.post(
    "/anime/{anime_id}/comments",
    status_code=201,
    response_model=CommentEnvelope,
    summary="Создание комментария к аниме",
    description="Доступно только Пользователю. Длина текста — от 1 до 2000 символов.",
    responses={
        400: {"model": ErrorEnvelope, "description": "VALIDATION_ERROR"},
        404: {"model": ErrorEnvelope, "description": "ANIME_NOT_FOUND"},
    },
    dependencies=[Depends(require_user_header)],
)
@allow_roles("USER")
def create_comment(anime_id: UUID, payload: CommentCreateRequest, request: Request) -> dict:
    account = current_account(request)
    with get_connection(request.app.state.settings) as conn:
        _ensure_anime(conn, anime_id)
        row = conn.execute(
            """
            INSERT INTO anime.comments (anime_id, account_id, body)
            VALUES (%s, %s, %s)
            RETURNING id
            """,
            (anime_id, account["id"], payload.body),
        ).fetchone()
        created = _comment_row(conn, row["id"])
    return {"data": _comment_payload(created, account)}


@router.patch(
    "/comments/{comment_id}",
    response_model=CommentEnvelope,
    summary="Редактирование своего комментария",
    description="Доступно только Пользователю и только для собственного комментария.",
    responses={
        403: {"model": ErrorEnvelope, "description": "FORBIDDEN"},
        404: {"model": ErrorEnvelope, "description": "COMMENT_NOT_FOUND"},
    },
    dependencies=[Depends(require_user_header)],
)
@allow_roles("USER")
def update_comment(comment_id: UUID, payload: CommentUpdateRequest, request: Request) -> dict:
    account = current_account(request)
    with get_connection(request.app.state.settings) as conn:
        current = _comment_row(conn, comment_id)
        if current is None:
            raise ApiError(404, "COMMENT_NOT_FOUND", "Комментарий с указанным ID не найден")
        if current["account_id"] != account["id"]:
            raise ApiError(403, "FORBIDDEN", "Редактировать можно только собственный комментарий")
        conn.execute("UPDATE anime.comments SET body = %s WHERE id = %s", (payload.body, comment_id))
        updated = _comment_row(conn, comment_id)
    return {"data": _comment_payload(updated, account)}


@router.delete(
    "/comments/{comment_id}",
    response_model=Envelope[CommentDeleteData],
    summary="Удаление комментария",
    description=(
        "Пользователь удаляет только свой комментарий; Оператор и Администратор "
        "могут удалить любой комментарий (модерация)."
    ),
    responses={
        403: {"model": ErrorEnvelope, "description": "FORBIDDEN"},
        404: {"model": ErrorEnvelope, "description": "COMMENT_NOT_FOUND"},
    },
    dependencies=[Depends(require_user_header)],
)
@allow_roles("USER", "OPERATOR", "ADMIN")
def delete_comment(comment_id: UUID, request: Request) -> dict:
    account = current_account(request)
    with get_connection(request.app.state.settings) as conn:
        current = conn.execute(
            "SELECT id, account_id FROM anime.comments WHERE id = %s", (comment_id,)
        ).fetchone()
        if current is None:
            raise ApiError(404, "COMMENT_NOT_FOUND", "Комментарий с указанным ID не найден")
        if account["role"] == "USER" and current["account_id"] != account["id"]:
            raise ApiError(403, "FORBIDDEN", "Пользователь может удалить только свой комментарий")
        conn.execute("DELETE FROM anime.comments WHERE id = %s", (comment_id,))
    return {"data": {"id": comment_id, "deleted": True}}

