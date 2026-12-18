"""Метки уровня доступа для маршрутов.

Метка ставится на функцию-обработчик, а middleware доступа читает её
при сборке приложения. Это исключает расхождение между проверкой прав
и записью в OpenAPI: одна и та же метка задаёт и правило, и документацию.
"""

from __future__ import annotations

from typing import Any, Callable, TypeVar


F = TypeVar("F", bound=Callable[..., Any])


def _mark(fn: F, kind: str, roles: tuple[str, ...] = ()) -> F:
    setattr(fn, "_access", {"kind": kind, "roles": roles})
    return fn


def public(fn: F) -> F:
    """Доступно без входа; X-User-Id необязателен, но если передан — проверяется."""

    return _mark(fn, "public")


def guest(fn: F) -> F:
    """Только для гостя: при активной сессии возвращается ALREADY_AUTHENTICATED."""

    return _mark(fn, "guest")


def authenticated(fn: F) -> F:
    """Любая активная роль: USER, OPERATOR или ADMIN."""

    return _mark(fn, "authenticated")


def allow_roles(*roles: str) -> Callable[[F], F]:
    """Только перечисленные роли."""

    def decorator(fn: F) -> F:
        return _mark(fn, "roles", tuple(roles))

    return decorator

