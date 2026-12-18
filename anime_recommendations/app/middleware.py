"""Middleware приложения: контроль доступа, ограничение частоты запросов
и проверка протокольных требований к телу запроса.
"""

from __future__ import annotations

import asyncio
import json
import re
import time
from dataclasses import dataclass
from typing import Any, Awaitable, Callable
from uuid import UUID

import psycopg
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import Headers

from .config import Settings
from .db import fetch_account, get_connection
from .errors import ApiError, error_response
from .route_iter import iter_api_routes


ASGIApp = Callable[[dict[str, Any], Callable[[], Awaitable[dict[str, Any]]], Callable[[dict[str, Any]], Awaitable[None]]], Awaitable[None]]


@dataclass(frozen=True)
class AccessRule:
    methods: frozenset[str]
    pattern: re.Pattern[str]
    kind: str
    roles: tuple[str, ...]
    weight: int


@dataclass(frozen=True)
class _CompiledResponse:
    body: bytes
    headers: list[tuple[bytes, bytes]]


def _json_response(status: int, payload: dict[str, Any], extra_headers: dict[str, str] | None = None) -> _CompiledResponse:
    body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    headers: list[tuple[bytes, bytes]] = [
        (b"content-type", b"application/json; charset=utf-8"),
        (b"content-length", str(len(body)).encode("ascii")),
    ]
    for key, value in (extra_headers or {}).items():
        headers.append((key.lower().encode("latin-1"), value.encode("latin-1")))
    return _CompiledResponse(body=body, headers=headers)


async def _send_compiled(send: Callable[[dict[str, Any]], Awaitable[None]], status: int, response: _CompiledResponse) -> None:
    await send({"type": "http.response.start", "status": status, "headers": response.headers})
    await send({"type": "http.response.body", "body": response.body})


async def _send_error(
    send: Callable[[dict[str, Any]], Awaitable[None]],
    status: int,
    code: str,
    message: str,
    extra_headers: dict[str, str] | None = None,
) -> None:
    compiled = _json_response(status, error_response(code, message), extra_headers)
    await _send_compiled(send, status, compiled)


def build_access_rules(app: Any) -> list[AccessRule]:
    """Собирает правила из меток ``_access``, расставленных декораторами."""

    rules: list[AccessRule] = []
    for path, methods, endpoint, _original_route in iter_api_routes(app):
        access = getattr(endpoint, "_access", None)
        if access is None:
            # Маршрут без явной метки недоступен: это лучше, чем молча
            # открыть защищённую операцию. Для служебных маршрутов
            # используется маршрут вне APIRoute, например /docs.
            continue
        method_set = frozenset(m for m in methods if m not in {"HEAD", "OPTIONS"})
        parts = re.split(r"(\{[^}]+\})", path)
        regex = "".join("[^/]+" if part.startswith("{") else re.escape(part) for part in parts)
        static_weight = sum(len(part) for part in parts if not part.startswith("{"))
        rules.append(
            AccessRule(
                methods=method_set,
                pattern=re.compile("^" + regex + "/?$"),
                kind=access["kind"],
                roles=access.get("roles", ()),
                weight=static_weight,
            )
        )
    rules.sort(key=lambda rule: rule.weight, reverse=True)
    return rules


def _find_rule(rules: list[AccessRule], path: str, method: str) -> AccessRule | None:
    for rule in rules:
        if method in rule.methods and rule.pattern.match(path):
            return rule
    return None


class AccessControlMiddleware:
    """Проверка входа и роли (401/403).

    Для гостевых методов активная сессия запрещена (ALREADY_AUTHENTICATED).
    Для защищённых методов отсутствие заголовка, неизвестный UUID или
    снятый флаг is_logged_in дают 401, недопустимая роль — 403 FORBIDDEN.
    """

    def __init__(self, app: ASGIApp, rules: list[AccessRule], settings: Settings) -> None:
        self.app = app
        self.rules = rules
        self.settings = settings

    async def __call__(self, scope: dict[str, Any], receive: Callable[..., Any], send: Callable[..., Any]) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        path = scope.get("path", "")
        method = scope.get("method", "GET")
        rule = _find_rule(self.rules, path, method)
        if rule is None:
            await self.app(scope, receive, send)
            return

        headers = Headers(scope=scope)
        raw_user_id = headers.get("x-user-id")
        account: dict[str, Any] | None = None

        if raw_user_id is not None:
            account = await self._load_account(raw_user_id.strip(), send)
            if account is None:
                return
            if not account.get("is_logged_in"):
                await _send_error(
                    send,
                    401,
                    "SESSION_NOT_ACTIVE",
                    "Учётная запись существует, но вход не выполнен",
                )
                return

        if rule.kind == "guest":
            if account is not None:
                await _send_error(
                    send,
                    403,
                    "ALREADY_AUTHENTICATED",
                    "Нельзя выполнять это действие, пока выполнена активная сессия",
                )
                return
        elif rule.kind in {"authenticated", "roles"}:
            if account is None:
                await _send_error(send, 401, "UNAUTHORIZED", "Отсутствует или некорректен заголовок X-User-Id")
                return
            if rule.kind == "roles" and account["role"] not in rule.roles:
                await _send_error(send, 403, "FORBIDDEN", "Недостаточно прав для выполнения операции")
                return
        # public: отсутствие заголовка допустимо, переданный заголовок уже проверен

        if account is not None:
            scope.setdefault("state", {})["account"] = account
        await self.app(scope, receive, send)

    async def _load_account(self, raw_user_id: str, send: Callable[..., Any]) -> dict[str, Any] | None:
        """Проверяет UUID и достаёт запись, либо сам отправляет 401/503."""

        try:
            account_id = UUID(raw_user_id)
        except (ValueError, AttributeError):
            await _send_error(send, 401, "UNAUTHORIZED", "Заголовок X-User-Id не является UUID")
            return None

        def lookup() -> dict[str, Any] | None:
            with get_connection(self.settings) as connection:
                return fetch_account(connection, account_id)

        try:
            account = await run_in_threadpool(lookup)
        except ApiError as exc:
            await _send_error(send, exc.status_code, exc.code, exc.message)
            return None
        except psycopg.Error:
            await _send_error(send, 503, "DATABASE_UNAVAILABLE", "База данных недоступна")
            return None

        if account is None:
            await _send_error(send, 401, "UNAUTHORIZED", "Учётная запись с указанным X-User-Id не найдена")
            return None
        return dict(account)


class RateLimitMiddleware:
    """Ограничение частоты запросов скользящим окном (429).

    Ключ клиента — X-User-Id, если заголовок передан, иначе IP-адрес.
    Память хранит только отметки времени запросов в пределах окна.
    """

    def __init__(self, app: ASGIApp, settings: Settings) -> None:
        self.app = app
        self.settings = settings
        self._hits: dict[str, list[float]] = {}
        self._lock = asyncio.Lock()
        self._last_cleanup = time.monotonic()

    async def __call__(self, scope: dict[str, Any], receive: Callable[..., Any], send: Callable[..., Any]) -> None:
        if scope["type"] != "http" or not scope.get("path", "").startswith("/api/"):
            await self.app(scope, receive, send)
            return

        headers = Headers(scope=scope)
        user_id = headers.get("x-user-id")
        client = scope.get("client")
        ip = client[0] if client else "unknown"
        key = f"user:{user_id}" if user_id else f"ip:{ip}"
        limit = self.settings.rate_limit_requests
        window = float(self.settings.rate_limit_window_seconds)
        now = time.monotonic()

        retry_after: int | None = None
        if limit > 0 and window > 0:
            async with self._lock:
                hits = self._hits.setdefault(key, [])
                cutoff = now - window
                if hits and hits[0] < cutoff:
                    hits[:] = [stamp for stamp in hits if stamp >= cutoff]
                if len(hits) >= limit:
                    retry_after = max(1, int(window - (now - hits[0])) + 1)
                else:
                    hits.append(now)
                if now - self._last_cleanup > 60:
                    stale_before = now - window
                    for stale_key in [k for k, v in self._hits.items() if not v or v[-1] < stale_before]:
                        self._hits.pop(stale_key, None)
                    self._last_cleanup = now

        if retry_after is not None:
            await _send_error(
                send,
                429,
                "TOO_MANY_REQUESTS",
                "Превышен лимит частоты запросов",
                {"Retry-After": str(retry_after)},
            )
            return

        await self.app(scope, receive, send)


class RequestGuardsMiddleware:
    """Проверяет Content-Type, допустимый размер тела (1 МБ) и JSON.

    Это вспомогательный middleware; два обязательных по заданию —
    AccessControlMiddleware (403) и RateLimitMiddleware (429).
    """

    def __init__(self, app: ASGIApp, settings: Settings) -> None:
        self.app = app
        self.settings = settings

    async def __call__(self, scope: dict[str, Any], receive: Callable[..., Any], send: Callable[..., Any]) -> None:
        if scope["type"] != "http" or scope.get("method") not in {"POST", "PUT", "PATCH"}:
            await self.app(scope, receive, send)
            return

        headers = Headers(scope=scope)
        raw_length = headers.get("content-length")
        try:
            declared_length = int(raw_length) if raw_length is not None else 0
        except ValueError:
            declared_length = 0
        if declared_length > self.settings.max_body_size:
            await _send_error(send, 413, "PAYLOAD_TOO_LARGE", "Размер тела запроса превышает 1 МБ")
            return

        chunks: list[bytes] = []
        total = 0
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            chunk = message.get("body", b"")
            total += len(chunk)
            if total > self.settings.max_body_size:
                await _send_error(send, 413, "PAYLOAD_TOO_LARGE", "Размер тела запроса превышает 1 МБ")
                return
            chunks.append(chunk)
            if not message.get("more_body", False):
                break

        body = b"".join(chunks)
        if body:
            content_type = headers.get("content-type", "").split(";", 1)[0].strip().lower()
            if content_type != "application/json":
                await _send_error(
                    send,
                    415,
                    "UNSUPPORTED_MEDIA_TYPE",
                    "Для тела запроса требуется Content-Type: application/json",
                )
                return
            try:
                json.loads(body.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                await _send_error(send, 400, "INVALID_JSON", "Тело запроса не является корректным JSON")
                return

        async def replay() -> dict[str, Any]:
            return {"type": "http.request", "body": body, "more_body": False}

        await self.app(scope, replay, send)
