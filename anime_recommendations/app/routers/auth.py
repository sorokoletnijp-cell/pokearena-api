"""Регистрация, подтверждение email, вход, восстановление пароля и выход."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request

from ..access import authenticated, guest
from ..db import get_connection
from ..deps import current_account, require_user_header
from ..errors import ApiError, validation_error
from ..schemas import (
    ConfirmEmailData,
    ConfirmEmailEnvelope,
    ConfirmEmailRequest,
    Envelope,
    ErrorEnvelope,
    LoginData,
    LoginEnvelope,
    LoginRequest,
    LogoutData,
    LogoutEnvelope,
    PasswordResetData,
    PasswordResetEnvelope,
    PasswordResetRequest,
    RegisterData,
    RegisterEnvelope,
    RegisterRequest,
)
from ..security import hash_password, verify_password


router = APIRouter(prefix="/api/v1/auth", tags=["Авторизация"])


@router.post(
    "/register",
    status_code=201,
    response_model=RegisterEnvelope,
    summary="Регистрация Пользователя",
    description=(
        "Создаёт учётную запись с ролью USER и неподтверждённым email. "
        "Само письмо не отправляется: клиент показывает необходимость подтверждения."
    ),
    responses={409: {"model": ErrorEnvelope, "description": "EMAIL_ALREADY_EXISTS или NICKNAME_ALREADY_EXISTS"}},
)
@guest
def register(payload: RegisterRequest, request: Request) -> dict:
    email = str(payload.email).lower()
    with get_connection(request.app.state.settings) as conn:
        password_hash = hash_password(payload.password, rounds=request.app.state.settings.bcrypt_rounds)
        row = conn.execute(
            """
            INSERT INTO anime.accounts (email, password_hash, nickname, full_name, role)
            VALUES (%s, %s, %s, %s, 'USER')
            ON CONFLICT DO NOTHING
            RETURNING id, email, nickname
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
            if any(item["nickname"] == payload.nickname for item in existing):
                raise ApiError(409, "NICKNAME_ALREADY_EXISTS", "Указанный никнейм уже используется другой учётной записью")
            raise ApiError(409, "NICKNAME_ALREADY_EXISTS", "Не удалось создать учётную запись: email или никнейм уже заняты")
    return {"data": {"accountId": row["id"], "email": row["email"], "nickname": row["nickname"]}}


@router.post(
    "/confirm-email",
    response_model=ConfirmEmailEnvelope,
    summary="Подтверждение email",
    description="Переводит email_confirmed в true для существующей учётной записи.",
    responses={
        404: {"model": ErrorEnvelope, "description": "ACCOUNT_NOT_FOUND"},
        409: {"model": ErrorEnvelope, "description": "EMAIL_ALREADY_CONFIRMED"},
    },
)
@guest
def confirm_email(payload: ConfirmEmailRequest, request: Request) -> dict:
    email = str(payload.email).lower()
    with get_connection(request.app.state.settings) as conn:
        row = conn.execute(
            "SELECT id, email_confirmed FROM anime.accounts WHERE email = %s", (email,)
        ).fetchone()
        if row is None:
            raise ApiError(404, "ACCOUNT_NOT_FOUND", "Учётная запись с таким email не найдена")
        if row["email_confirmed"]:
            raise ApiError(409, "EMAIL_ALREADY_CONFIRMED", "Этот email уже подтверждён")
        conn.execute("UPDATE anime.accounts SET email_confirmed = true WHERE id = %s", (row["id"],))
    return {"data": {"emailConfirmed": True}}


@router.post(
    "/login",
    response_model=LoginEnvelope,
    summary="Вход в учётную запись",
    description=(
        "Проверяет email и пароль, устанавливает is_logged_in = true и возвращает id, "
        "который далее передаётся в заголовке X-User-Id. Неподтверждённый email не пускает в систему."
    ),
    responses={
        403: {"model": ErrorEnvelope, "description": "EMAIL_NOT_CONFIRMED или ALREADY_AUTHENTICATED"},
        401: {"model": ErrorEnvelope, "description": "INVALID_CREDENTIALS"},
    },
)
@guest
def login(payload: LoginRequest, request: Request) -> dict:
    email = payload.email.lower()
    with get_connection(request.app.state.settings) as conn:
        row = conn.execute(
            """
            SELECT id, email, nickname, full_name, role, password_hash, email_confirmed
            FROM anime.accounts WHERE email = %s
            """,
            (email,),
        ).fetchone()
        if row is None or not verify_password(payload.password, row["password_hash"]):
            raise ApiError(401, "INVALID_CREDENTIALS", "Неверный email или пароль")
        if not row["email_confirmed"]:
            raise ApiError(403, "EMAIL_NOT_CONFIRMED", "Email ещё не подтверждён")
        conn.execute("UPDATE anime.accounts SET is_logged_in = true WHERE id = %s", (row["id"],))
    return {
        "data": {
            "id": row["id"],
            "email": row["email"],
            "nickname": row["nickname"],
            "fullName": row["full_name"],
            "role": row["role"],
        }
    }


@router.post(
    "/password-reset",
    response_model=PasswordResetEnvelope,
    summary="Восстановление пароля",
    description=(
        "Одним запросом задаёт новый пароль. Доступно только для подтверждённой "
        "учётной записи; после смены флаг is_logged_in сбрасывается."
    ),
    responses={
        403: {"model": ErrorEnvelope, "description": "EMAIL_NOT_CONFIRMED или ALREADY_AUTHENTICATED"},
        404: {"model": ErrorEnvelope, "description": "ACCOUNT_NOT_FOUND"},
    },
)
@guest
def password_reset(payload: PasswordResetRequest, request: Request) -> dict:
    email = str(payload.email).lower()
    with get_connection(request.app.state.settings) as conn:
        row = conn.execute(
            "SELECT id, email_confirmed FROM anime.accounts WHERE email = %s", (email,)
        ).fetchone()
        if row is None:
            raise ApiError(404, "ACCOUNT_NOT_FOUND", "Учётная запись с таким email не найдена")
        if not row["email_confirmed"]:
            raise ApiError(403, "EMAIL_NOT_CONFIRMED", "Email учётной записи не подтверждён")
        password_hash = hash_password(payload.newPassword, rounds=request.app.state.settings.bcrypt_rounds)
        conn.execute(
            "UPDATE anime.accounts SET password_hash = %s, is_logged_in = false WHERE id = %s",
            (password_hash, row["id"]),
        )
    return {"data": {"passwordChanged": True}}


@router.post(
    "/logout",
    response_model=LogoutEnvelope,
    summary="Выход из учётной записи",
    description="Снимает флаг is_logged_in у учётной записи из X-User-Id. Тело запроса отсутствует.",
    dependencies=[Depends(require_user_header)],
)
@authenticated
def logout(request: Request) -> dict:
    account = current_account(request)
    with get_connection(request.app.state.settings) as conn:
        updated = conn.execute(
            "UPDATE anime.accounts SET is_logged_in = false WHERE id = %s AND is_logged_in = true RETURNING id",
            (account["id"],),
        ).fetchone()
    if updated is None:
        raise ApiError(401, "SESSION_NOT_ACTIVE", "Учётная запись существует, но вход не выполнен")
    return {"data": {"loggedOut": True}}
