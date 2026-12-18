"""Администрирование учётных записей: Пользователи и Операторы."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request

from ..access import allow_roles
from ..db import get_connection
from ..deps import current_account, require_user_header
from ..errors import ApiError, validation_error
from ..schemas import (
    AccountData,
    AccountEnvelope,
    AccountListEnvelope,
    AccountUpdateRequest,
    CreateOperatorRequest,
    DeletedData,
    Envelope,
    ErrorEnvelope,
)
from ..security import hash_password
from .common import account_admin, account_changes, ensure_nickname_free


router = APIRouter(prefix="/api/v1", tags=["Учётные записи"])


ACCOUNT_ADMIN_SELECT = """
    SELECT id, email, nickname, full_name, role, email_confirmed, is_logged_in, created_at
    FROM anime.accounts
"""


def _can_manage(caller: dict[str, Any], target: dict[str, Any]) -> bool:
    if caller["role"] == "ADMIN":
        return target["role"] in {"USER", "OPERATOR"}
    if caller["role"] == "OPERATOR":
        return target["role"] == "USER"
    return False


def _load_target(conn: Any, user_id: UUID, caller: dict[str, Any]) -> dict[str, Any]:
    target = conn.execute(ACCOUNT_ADMIN_SELECT + " WHERE id = %s", (user_id,)).fetchone()
    if target is None:
        raise ApiError(404, "ACCOUNT_NOT_FOUND", "Целевая учётная запись не найдена")
    if not _can_manage(caller, target):
        raise ApiError(403, "FORBIDDEN", "Недостаточно прав для работы с этой учётной записью")
    return target


@router.get(
    "/users",
    response_model=AccountListEnvelope,
    summary="Список учётных записей",
    description=(
        "Оператор видит только Пользователей (role=USER) и не может запросить OPERATOR. "
        "Администратор видит Пользователей и Операторов; role=ADMIN недопустим."
    ),
    responses={
        400: {"model": ErrorEnvelope, "description": "INVALID_ROLE_FILTER"},
        403: {"model": ErrorEnvelope, "description": "FORBIDDEN (Оператор запрашивает OPERATOR)"},
    },
    dependencies=[Depends(require_user_header)],
)
@allow_roles("OPERATOR", "ADMIN")
def list_users(
    request: Request,
    role: str | None = Query(default=None, description="USER или OPERATOR"),
) -> dict:
    caller = current_account(request)
    if role is not None and role not in {"USER", "OPERATOR"}:
        raise ApiError(
            400,
            "INVALID_ROLE_FILTER",
            "Значение role должно быть USER или OPERATOR",
            [{"field": "role", "message": "Допустимо: USER, OPERATOR"}],
        )
    if caller["role"] == "OPERATOR":
        if role == "OPERATOR":
            raise ApiError(403, "FORBIDDEN", "Оператор не может просматривать Операторов")
        roles = ["USER"]
    else:
        roles = [role] if role else ["USER", "OPERATOR"]
    with get_connection(request.app.state.settings) as conn:
        rows = conn.execute(
            ACCOUNT_ADMIN_SELECT + " WHERE role = ANY(%s) ORDER BY created_at ASC, nickname ASC",
            (roles,),
        ).fetchall()
    return {"data": [account_admin(row) for row in rows]}


@router.get(
    "/users/{user_id}",
    response_model=AccountEnvelope,
    summary="Одна учётная запись",
    description="Оператор — только Пользователь; Администратор — Пользователь или Оператор.",
    responses={
        403: {"model": ErrorEnvelope, "description": "FORBIDDEN"},
        404: {"model": ErrorEnvelope, "description": "ACCOUNT_NOT_FOUND"},
    },
    dependencies=[Depends(require_user_header)],
)
@allow_roles("OPERATOR", "ADMIN")
def get_user(user_id: UUID, request: Request) -> dict:
    caller = current_account(request)
    with get_connection(request.app.state.settings) as conn:
        target = _load_target(conn, user_id, caller)
    return {"data": account_admin(target)}


@router.patch(
    "/users/{user_id}",
    response_model=AccountEnvelope,
    summary="Редактирование учётной записи",
    description=(
        "Изменяются только nickname и fullName. Оператор — только для Пользователей, "
        "Администратор — для Пользователей и Операторов. role/email/password недоступны."
    ),
    responses={
        400: {"model": ErrorEnvelope, "description": "VALIDATION_ERROR, UNSUPPORTED_FIELD"},
        403: {"model": ErrorEnvelope, "description": "FORBIDDEN"},
        404: {"model": ErrorEnvelope, "description": "ACCOUNT_NOT_FOUND"},
        409: {"model": ErrorEnvelope, "description": "NICKNAME_ALREADY_EXISTS"},
    },
    dependencies=[Depends(require_user_header)],
)
@allow_roles("OPERATOR", "ADMIN")
def update_user(user_id: UUID, payload: AccountUpdateRequest, request: Request) -> dict:
    caller = current_account(request)
    changes = account_changes(payload)
    with get_connection(request.app.state.settings) as conn:
        _load_target(conn, user_id, caller)
        if "nickname" in changes:
            ensure_nickname_free(conn, changes["nickname"], exclude_id=user_id)
        column_names = {"nickname": "nickname", "fullName": "full_name"}
        params: list[Any] = [*changes.values(), user_id]
        assignments = ", ".join(f"{column_names[name]} = %s" for name in changes)
        row = conn.execute(
            f"UPDATE anime.accounts SET {assignments} WHERE id = %s "
            "RETURNING id, email, nickname, full_name, role, email_confirmed, created_at",
            params,
        ).fetchone()
    return {"data": account_admin(row)}


@router.post(
    "/operators",
    status_code=201,
    response_model=AccountEnvelope,
    summary="Создание Оператора",
    description="Доступно только Администратору. Email Оператора считается подтверждённым.",
    responses={
        409: {"model": ErrorEnvelope, "description": "EMAIL_ALREADY_EXISTS или NICKNAME_ALREADY_EXISTS"},
    },
    dependencies=[Depends(require_user_header)],
)
@allow_roles("ADMIN")
def create_operator(payload: CreateOperatorRequest, request: Request) -> dict:
    email = str(payload.email).lower()
    with get_connection(request.app.state.settings) as conn:
        password_hash = hash_password(payload.password, rounds=request.app.state.settings.bcrypt_rounds)
        row = conn.execute(
            """
            INSERT INTO anime.accounts (
                email, password_hash, nickname, full_name, role, email_confirmed, is_logged_in
            )
            VALUES (%s, %s, %s, %s, 'OPERATOR', true, false)
            ON CONFLICT DO NOTHING
            RETURNING id, email, nickname, full_name, role, email_confirmed, created_at
            """,
            (email, password_hash, payload.nickname, payload.fullName),
        ).fetchone()
        if row is None:
            existing = conn.execute(
                "SELECT email, nickname FROM anime.accounts WHERE email = %s OR nickname = %s",
                (email, payload.nickname),
            ).fetchall()
            if any(item["email"] == email for item in existing):
                raise ApiError(409, "EMAIL_ALREADY_EXISTS", "Указанный email уже зарегистрирован")
            raise ApiError(409, "NICKNAME_ALREADY_EXISTS", "Указанный никнейм уже используется")
    return {"data": account_admin(row)}


@router.delete(
    "/operators/{operator_id}",
    response_model=Envelope[DeletedData],
    summary="Удаление Оператора",
    description="Доступно только Администратору и только для учётной записи с ролью OPERATOR.",
    responses={404: {"model": ErrorEnvelope, "description": "ACCOUNT_NOT_FOUND"}},
    dependencies=[Depends(require_user_header)],
)
@allow_roles("ADMIN")
def delete_operator(operator_id: UUID, request: Request) -> dict:
    with get_connection(request.app.state.settings) as conn:
        target = conn.execute(
            "SELECT id, role FROM anime.accounts WHERE id = %s", (operator_id,)
        ).fetchone()
        if target is None or target["role"] != "OPERATOR":
            raise ApiError(404, "ACCOUNT_NOT_FOUND", "Учётная запись Оператора не найдена")
        conn.execute("DELETE FROM anime.accounts WHERE id = %s", (operator_id,))
    return {"data": {"id": operator_id, "deleted": True}}

