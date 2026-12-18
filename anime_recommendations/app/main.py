"""Сборка FastAPI-приложения «Сервис рекомендаций аниме»."""

from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from typing import Any

import psycopg
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.openapi.utils import get_openapi
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from .config import Settings, load_settings
from .access import public
from .bootstrap import ensure_database_initialized
from .errors import ApiError, error_response
from .middleware import (
    AccessControlMiddleware,
    RateLimitMiddleware,
    RequestGuardsMiddleware,
    build_access_rules,
)
from .routers import account, anime, auth, catalog, comments, health, ratings, studios, users
from .route_iter import iter_api_routes


logger = logging.getLogger("anime_service")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


DESCRIPTION = """
Учебный серверный сервис рекомендаций аниме (лабораторная работа №4 по ТРПО).

**Протокол и формат.** HTTP, JSON в кодировке UTF-8, базовый путь `/api/v1`.
Успешный ответ имеет вид `{"data": ...}`, ошибка —
`{"error": {"code", "message", "details"}}`.

**Аутентификация.** После `POST /api/v1/auth/login` идентификатор записи
передаётся в заголовке `X-User-Id`. Флаг `is_logged_in` хранится в БД;
выход снимает его. Заголовок обязателен для защищённых методов и необязателен
для публичных (в карточке аниме он нужен для `myRating`, в списке комментариев —
для `isOwn`).

**Роли.** Гость (без заголовка), USER, OPERATOR, ADMIN. Проверка прав выполнена
`AccessControlMiddleware`; ограничение частоты — `RateLimitMiddleware`
(по умолчанию 60 запросов за 60 секунд, ответ 429 с `Retry-After`).

**Общие ошибки.** 400 `VALIDATION_ERROR`/`INVALID_JSON`, 404 `ROUTE_NOT_FOUND`,
405 `METHOD_NOT_ALLOWED`, 413 `PAYLOAD_TOO_LARGE` (тело больше 1 МБ),
415 `UNSUPPORTED_MEDIA_TYPE`, 429 `TOO_MANY_REQUESTS`, 500 `INTERNAL_ERROR`,
503 `DATABASE_UNAVAILABLE`. Полный реестр кодов приведён в отчёте и в ТЗ.
"""


TAGS_METADATA = [
    {"name": "Авторизация", "description": "Регистрация, подтверждение email, вход, восстановление пароля и выход."},
    {"name": "Учётная запись", "description": "Профиль текущей учётной записи."},
    {"name": "Справочники", "description": "Жанры, типы, сезоны, статусы и возрастные рейтинги."},
    {"name": "Аниме", "description": "Каталог, поиск, фильтрация, сортировка и CRUD аниме."},
    {"name": "Студии", "description": "Студии анимации и вычисляемый рейтинг студий."},
    {"name": "Оценки", "description": "Оценки Пользователей и пересчёт рейтингов."},
    {"name": "Комментарии", "description": "Комментарии к аниме и их модерация."},
    {"name": "Учётные записи", "description": "Администрирование Пользователей и Операторов."},
    {"name": "Служебные", "description": "Проверка состояния развёрнутого сервера и базы данных."},
]


def _error_schema() -> dict[str, Any]:
    return {"$ref": "#/components/schemas/ErrorEnvelope"}


def _install_validation_handlers(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def handle_api_error(request: Request, exc: ApiError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content=exc.payload(),
            headers=exc.headers or None,
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
        errors = list(exc.errors())
        if any(error.get("type") == "json_invalid" for error in errors):
            return JSONResponse(
                status_code=400,
                content=error_response("INVALID_JSON", "Тело запроса не является корректным JSON"),
            )

        details: list[dict[str, Any]] = []
        for error in errors:
            location = [str(part) for part in error.get("loc", ()) if part not in {"body", "query", "path", "header"}]
            field_name = ".".join(location) if location else None
            details.append({"field": field_name, "message": error.get("msg", "Некорректное значение")})
        return JSONResponse(
            status_code=400,
            content={
                "error": {
                    "code": "VALIDATION_ERROR",
                    "message": "Переданные данные не прошли проверку",
                    "details": details,
                }
            },
        )

    @app.exception_handler(StarletteHTTPException)
    async def handle_http_exception(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        if exc.status_code == 404:
            code, message = "ROUTE_NOT_FOUND", "Маршрут с указанным путём не найден"
        elif exc.status_code == 405:
            code, message = "METHOD_NOT_ALLOWED", "HTTP-метод не поддерживается для указанного маршрута"
        else:
            code, message = "HTTP_ERROR", str(exc.detail)
        return JSONResponse(
            status_code=exc.status_code,
            content=error_response(code, message),
            headers=exc.headers or None,
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("Необработанная ошибка при %s %s", request.method, request.url.path)
        return JSONResponse(
            status_code=500,
            content=error_response("INTERNAL_ERROR", "Внутренняя ошибка сервера"),
        )


def _install_openapi(app: FastAPI) -> None:
    access_by_route: dict[tuple[str, str], dict[str, Any]] = {}
    for path, methods, endpoint, _original in iter_api_routes(app):
        access = getattr(endpoint, "_access", None)
        if access is not None:
            for method in methods:
                access_by_route[(path, method.lower())] = access

    def custom_openapi() -> dict[str, Any]:
        if app.openapi_schema:
            return app.openapi_schema
        schema = get_openapi(
            title=app.title,
            version=app.version,
            description=app.description,
            routes=app.routes,
            tags=TAGS_METADATA,
        )
        # Относительный URL заставляет Swagger UI выполнять запросы к тому же
        # origin, на котором открыта документация (удобно при смене порта).
        schema.setdefault("servers", [{"url": "/", "description": "Текущий запущенный сервер"}])

        common = {
            "400": "Ошибка валидации или некорректное тело запроса",
            "429": "Превышен лимит частоты запросов (TOO_MANY_REQUESTS)",
            "500": "Внутренняя ошибка сервера (INTERNAL_ERROR)",
            "503": "База данных недоступна (DATABASE_UNAVAILABLE)",
        }
        body_common = {
            "413": "Тело запроса больше 1 МБ (PAYLOAD_TOO_LARGE)",
            "415": "Отсутствует или неверен Content-Type (UNSUPPORTED_MEDIA_TYPE)",
        }

        for path, path_item in schema.get("paths", {}).items():
            for method, operation in path_item.items():
                if method.lower() not in {"get", "post", "put", "patch", "delete", "options", "head"}:
                    continue
                responses = operation.setdefault("responses", {})
                # FastAPI всегда добавляет 422 HTTPValidationError. Наш обработчик
                # возвращает на ошибки валидации 400, поэтому лишнюю схему убираем.
                validation_schema = (
                    responses.get("422", {})
                    .get("content", {})
                    .get("application/json", {})
                    .get("schema", {})
                    .get("$ref", "")
                )
                if validation_schema.endswith("HTTPValidationError"):
                    responses.pop("422", None)

                access = access_by_route.get((path, method.lower()), {})
                kind = access.get("kind")
                if kind in {"authenticated", "roles"}:
                    base_description = "Требуется активная сессия: UNAUTHORIZED или SESSION_NOT_ACTIVE"
                    if "401" not in responses:
                        responses["401"] = {
                            "description": base_description,
                            "content": {"application/json": {"schema": _error_schema()}},
                        }
                    if "403" not in responses:
                        responses["403"] = {
                            "description": "FORBIDDEN: роль не имеет права на операцию",
                            "content": {"application/json": {"schema": _error_schema()}},
                        }
                elif kind == "guest" and "403" not in responses:
                    responses["403"] = {
                        "description": "ALREADY_AUTHENTICATED: действие доступно только гостю",
                        "content": {"application/json": {"schema": _error_schema()}},
                    }

                for status_text, description in common.items():
                    if status_text not in responses:
                        responses[status_text] = {
                            "description": description,
                            "content": {"application/json": {"schema": _error_schema()}},
                        }
                if method.lower() in {"post", "put", "patch"}:
                    for status_text, description in body_common.items():
                        if status_text not in responses:
                            responses[status_text] = {
                                "description": description,
                                "content": {"application/json": {"schema": _error_schema()}},
                            }

        app.openapi_schema = schema
        return schema

    app.openapi = custom_openapi  # type: ignore[method-assign]


def create_app(settings: Settings | None = None) -> FastAPI:
    """Создаёт приложение. Фабрика позволяет тестам подменить настройки."""

    settings = settings or load_settings()
    @asynccontextmanager
    async def lifespan(application: FastAPI):
        """На свежей базе хостинга создаём схему и загружает seed-данные."""

        state = "existing"
        attempts = 8
        for attempt in range(attempts):
            try:
                state = await asyncio.to_thread(
                    ensure_database_initialized, application.state.settings
                )
                break
            except psycopg.OperationalError as exc:
                logger.warning(
                    "База данных ещё недоступна (попытка %s из %s): %s",
                    attempt + 1,
                    attempts,
                    exc,
                )
                if attempt == attempts - 1:
                    raise
                await asyncio.sleep(2)
        logger.info("Инициализация базы данных: %s", state)
        yield

    app = FastAPI(
        title="Сервис рекомендаций аниме",
        version="1.0.0",
        description=DESCRIPTION,
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url="/openapi.json",
        lifespan=lifespan,
    )
    app.state.settings = settings
    for router in (
        auth.router,
        account.router,
        catalog.router,
        health.router,
        anime.router,
        studios.router,
        ratings.router,
        comments.router,
        users.router,
    ):
        app.include_router(router)

    @app.get("/", include_in_schema=False)
    @public
    async def root() -> dict[str, str]:
        """Короткая служебная страница для проверки доступности сервиса."""

        return {
            "name": "Сервис рекомендаций аниме",
            "docs": "/docs",
            "health": "/health",
        }

    _install_validation_handlers(app)
    _install_openapi(app)

    # Проверяем, что каждый APIRoute имеет метку доступа: забытая метка
    # означала бы маршрут без проверки прав.
    for path, _methods, endpoint, _original in iter_api_routes(app):
        if getattr(endpoint, "_access", None) is None:
            raise RuntimeError(f"Маршрут без метки доступа: {path}")

    rules = build_access_rules(app)
    # Порядок: последний добавленный middleware — внешний. AccessControl
    # проверяет вход/роль, затем RateLimit считает запрос, затем RequestGuards
    # проверяет тело. Все три работают до обращения к обработчику.
    app.add_middleware(RequestGuardsMiddleware, settings=settings)
    app.add_middleware(RateLimitMiddleware, settings=settings)
    app.add_middleware(AccessControlMiddleware, rules=rules, settings=settings)
    return app


app = create_app()
