"""Единый обход маршрутов для разных версий FastAPI.

В FastAPI 0.168 включённые роутеры хранятся в app.routes как ленивые
_IncludedRouter, поэтому обычный isinstance(route, APIRoute) их не видит.
Функция iter_route_contexts учитывает и старый, и новый вариант.
"""

from __future__ import annotations

from typing import Any, Iterator

from fastapi.routing import APIRoute

try:  # FastAPI >= 0.168
    from fastapi.routing import iter_route_contexts
except ImportError:  # pragma: no cover - старые версии FastAPI
    iter_route_contexts = None  # type: ignore[assignment]


def iter_api_routes(app: Any) -> Iterator[tuple[str, set[str], Any, APIRoute]]:
    """Возвращает (путь с префиксом, методы, endpoint, исходный APIRoute)."""

    if iter_route_contexts is not None:
        for context in iter_route_contexts(app.routes):
            original = context.original_route
            if isinstance(original, APIRoute):
                yield context.path or original.path, set(context.methods or set()), context.endpoint, original
        return

    for route in app.routes:
        if isinstance(route, APIRoute):
            yield route.path, set(route.methods or set()), route.endpoint, route

