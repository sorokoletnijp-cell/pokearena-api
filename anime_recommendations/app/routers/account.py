"""Просмотр и редактирование собственной учётной записи."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request

from ..access import authenticated
from ..db import get_connection
from ..deps import current_account, require_user_header
from ..schemas import AccountUpdateRequest, ErrorEnvelope, ProfileEnvelope
from .common import account_changes, account_profile, ensure_nickname_free


router = APIRouter(prefix="/api/v1/account", tags=["Учётная запись"])


@router.get(
    "",
    response_model=ProfileEnvelope,
    summary="Получение данных своей учётной записи",
    description="Возвращает профиль авторизованной записи без хэша пароля.",
    dependencies=[Depends(require_user_header)],
)
@authenticated
def get_account(request: Request) -> dict:
    return {"data": account_profile(current_account(request))}


@router.patch(
    "",
    response_model=ProfileEnvelope,
    summary="Редактирование своей учётной записи",
    description=(
        "Позволяет изменить только nickname и/или fullName. Попытка передать role, "
        "email или password даёт 400 UNSUPPORTED_FIELD."
    ),
    responses={
        400: {"model": ErrorEnvelope, "description": "VALIDATION_ERROR, UNSUPPORTED_FIELD"},
        409: {"model": ErrorEnvelope, "description": "NICKNAME_ALREADY_EXISTS"},
    },
    dependencies=[Depends(require_user_header)],
)
@authenticated
def update_account(payload: AccountUpdateRequest, request: Request) -> dict:
    changes = account_changes(payload)
    account = current_account(request)
    column_names = {"nickname": "nickname", "fullName": "full_name"}
    with get_connection(request.app.state.settings) as conn:
        if "nickname" in changes:
            ensure_nickname_free(conn, changes["nickname"], exclude_id=account["id"])
        assignments = ", ".join(f"{column_names[name]} = %s" for name in changes)
        params = [*changes.values(), account["id"]]
        row = conn.execute(
            f"""
            UPDATE anime.accounts
            SET {assignments}
            WHERE id = %s
            RETURNING id, email, nickname, full_name, role, email_confirmed, is_logged_in, created_at
            """,
            params,
        ).fetchone()
    if row is None:
        # middleware уже проверил запись; сюда можно попасть только при гонке удаления
        from ..errors import ApiError

        raise ApiError(401, "UNAUTHORIZED", "Учётная запись не найдена")
    return {"data": account_profile(row)}

