"""Зависимости FastAPI и получение текущей учётной записи."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import Header, Request

from .errors import ApiError





def optional_user_header(
    x_user_id: Annotated[
        str | None,
        Header(
            alias="X-User-Id",
            description=(
                "Необязательный UUID вошедшей записи. Нужен, чтобы получить "
                "myRating/isOwn; при отсутствии запрос обрабатывается как гостевой."
            ),
            examples=["11111111-1111-4111-8111-111111111103"],
        ),
    ] = None,
) -> str | None:
    """Заголовок, необязательный для публичных методов."""

    return x_user_id


def require_user_header(
    x_user_id: Annotated[
        str,
        Header(
            alias="X-User-Id",
            description=(
                "UUID вошедшей учётной записи. Проверяется middleware доступа: "
                "401 UNAUTHORIZED / SESSION_NOT_ACTIVE, 403 FORBIDDEN."
            ),
            examples=["11111111-1111-4111-8111-111111111103"],
        ),
    ],
) -> str:
    """Обязательный заголовок для защищённых методов."""

    return x_user_id


def current_account(request: Request) -> dict[str, Any]:
    """Учётная запись, которую middleware доступа положила в request.state."""

    account = getattr(request.state, "account", None)
    if account is None:  # defensive: не должно случаться для защищённого маршрута
        raise ApiError(401, "UNAUTHORIZED", "Требуется активная сессия")
    return account


def optional_account(request: Request) -> dict[str, Any] | None:
    return getattr(request.state, "account", None)
