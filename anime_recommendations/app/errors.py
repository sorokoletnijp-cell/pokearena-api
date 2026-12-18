"""Единый формат ошибок и вспомогательные исключения."""

from __future__ import annotations

from typing import Any


class ApiError(Exception):
    """Доменная или протокольная ошибка с HTTP-статусом и кодом."""

    def __init__(
        self,
        status_code: int,
        code: str,
        message: str,
        details: list[dict[str, Any]] | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.details = details or []
        self.headers = headers or {}

    def payload(self) -> dict[str, Any]:
        return {
            "error": {
                "code": self.code,
                "message": self.message,
                "details": self.details,
            }
        }


def validation_error(message: str = "Переданные данные не прошли проверку", **details: str) -> ApiError:
    """Удобный конструктор ошибки валидации."""

    formatted = [{"field": field, "message": text} for field, text in details.items()]
    return ApiError(400, "VALIDATION_ERROR", message, formatted)


def error_response(code: str, message: str, details: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """Тело ответа об ошибке в том же виде, что и у ApiError."""

    return {
        "error": {
            "code": code,
            "message": message,
            "details": details or [],
        }
    }


def error_responses(*codes: int) -> dict[int | str, dict[str, Any]]:
    """Заготовки описаний ошибок для OpenAPI.

    Используется как ``responses=error_responses(403, 409)``. Модель
    ErrorEnvelope добавляется FastAPI автоматически из схем.
    """

    descriptions: dict[int, tuple[str, str]] = {
        400: ("Ошибка валидации или протокола", "VALIDATION_ERROR / INVALID_JSON"),
        401: ("Требуется активная сессия", "UNAUTHORIZED / SESSION_NOT_ACTIVE"),
        403: ("Недостаточно прав", "FORBIDDEN / ALREADY_AUTHENTICATED / EMAIL_NOT_CONFIRMED"),
        404: ("Ресурс не найден", "ANIME_NOT_FOUND / STUDIO_NOT_FOUND / ACCOUNT_NOT_FOUND и др."),
        409: ("Конфликт данных", "EMAIL_ALREADY_EXISTS / NICKNAME_ALREADY_EXISTS и др."),
        422: ("Семантическая ошибка", "NEXT_EPISODE_DATE_INVALID"),
        429: ("Превышен лимит запросов", "TOO_MANY_REQUESTS"),
    }
    result: dict[int | str, dict[str, Any]] = {}
    for status_code in codes:
        description, codes_text = descriptions.get(status_code, ("Ошибка", "ERROR"))
        result[status_code] = {"description": f"{description}: {codes_text}"}
    return result

