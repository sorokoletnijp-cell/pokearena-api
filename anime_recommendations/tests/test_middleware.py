"""Тесты middleware, протокольных ошибок и ограничения частоты запросов."""

from __future__ import annotations

from dataclasses import replace

from fastapi.testclient import TestClient

from app.main import create_app
from tests.support import ANIME_LAIN, USER1_ID, USER2_ID


def code(response) -> str:
    return response.json()["error"]["code"]


def test_rate_limit_returns_429(client, test_settings):
    limited = create_app(replace(test_settings, rate_limit_requests=3, rate_limit_window_seconds=60))
    with TestClient(limited) as limited_client:
        for _ in range(3):
            assert limited_client.get("/api/v1/dictionaries").status_code == 200
        blocked = limited_client.get("/api/v1/dictionaries")
        assert blocked.status_code == 429
        assert code(blocked) == "TOO_MANY_REQUESTS"
        assert int(blocked.headers["Retry-After"]) >= 1




def test_payload_too_large(client, test_settings):
    small = create_app(replace(test_settings, max_body_size=128))
    with TestClient(small) as small_client:
        payload = {"email": "a" * 200, "password": "x" * 20}
        response = small_client.post("/api/v1/auth/login", json=payload)
        assert response.status_code == 413
        assert code(response) == "PAYLOAD_TOO_LARGE"


def test_content_type_required_for_body(client):
    body = b'{"email":"user1@anime.example","password":"User12345!"}'
    wrong = client.post(
        "/api/v1/auth/login", content=body, headers={"Content-Type": "text/plain"}
    )
    assert wrong.status_code == 415
    assert code(wrong) == "UNSUPPORTED_MEDIA_TYPE"

    missing = client.post("/api/v1/auth/login", content=body)
    assert missing.status_code == 415
    assert code(missing) == "UNSUPPORTED_MEDIA_TYPE"


def test_invalid_json(client):
    response = client.post(
        "/api/v1/auth/login",
        content=b'{"email": "user1@anime.example", ',
        headers={"Content-Type": "application/json"},
    )
    assert response.status_code == 400
    assert code(response) == "INVALID_JSON"


def test_empty_body_is_validation_error(client):
    response = client.post("/api/v1/auth/login")
    assert response.status_code == 400
    assert code(response) == "VALIDATION_ERROR"
    assert response.json()["error"]["details"]


def test_route_and_method_errors(client):
    not_found = client.get("/api/v1/no-such-route")
    assert not_found.status_code == 404
    assert code(not_found) == "ROUTE_NOT_FOUND"

    method = client.post("/api/v1/dictionaries")
    assert method.status_code == 405
    assert code(method) == "METHOD_NOT_ALLOWED"


def test_public_method_still_validates_header_if_present(client):
    no_header = client.get(f"/api/v1/anime/{ANIME_LAIN}")
    assert no_header.status_code == 200

    invalid = client.get(
        f"/api/v1/anime/{ANIME_LAIN}", headers={"X-User-Id": "not-a-uuid"}
    )
    assert invalid.status_code == 401
    assert code(invalid) == "UNAUTHORIZED"

    inactive = client.get(
        f"/api/v1/anime/{ANIME_LAIN}", headers={"X-User-Id": USER2_ID}
    )
    assert inactive.status_code == 401
    assert code(inactive) == "SESSION_NOT_ACTIVE"


def test_domain_errors_have_uniform_envelope(client):
    for response in [
        client.get("/api/v1/anime/no-such-id"),
        client.get("/api/v1/anime/99999999-9999-4999-8999-999999999999"),
    ]:
        payload = response.json()
        assert set(payload) == {"error"}
        assert set(payload["error"]) == {"code", "message", "details"}
        assert isinstance(payload["error"]["details"], list)


def test_rate_limit_counts_authenticated_requests_separately(client, test_settings):
    limited = create_app(replace(test_settings, rate_limit_requests=2, rate_limit_window_seconds=60))
    headers = {"X-User-Id": USER1_ID}
    with TestClient(limited) as limited_client:
        for _ in range(2):
            assert limited_client.get("/api/v1/account", headers=headers).status_code == 200
        blocked = limited_client.get("/api/v1/account", headers=headers)
        assert blocked.status_code == 429
        # Гость (без заголовка) в этой же приложении ещё не расходовал свой лимит.
        assert limited_client.get("/api/v1/dictionaries").status_code == 200
