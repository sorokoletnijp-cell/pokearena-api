"""Тесты Auth flow: регистрация, email, вход, пароль, сессия и профиль."""

from __future__ import annotations

from tests.support import (
    ADMIN_EMAIL,
    OPERATOR_EMAIL,
    OPERATOR_ID,
    PASSWORD,
    USER1_EMAIL,
    USER1_ID,
    USER2_EMAIL,
)


NEW_USER = {
    "email": "new.viewer@anime.example",
    "password": "Anime2026!",
    "nickname": "FreshViewer",
    "fullName": "Новиков Пётр Сергеевич",
}


def code(response) -> str:
    return response.json()["error"]["code"]


def test_register_then_confirm_and_login(client):
    response = client.post("/api/v1/auth/register", json=NEW_USER)
    assert response.status_code == 201
    created = response.json()["data"]
    assert created["email"] == NEW_USER["email"]
    assert created["nickname"] == NEW_USER["nickname"]
    assert created["accountId"]

    # Неподтверждённый email не пускает в систему.
    login = client.post(
        "/api/v1/auth/login",
        json={"email": NEW_USER["email"], "password": NEW_USER["password"]},
    )
    assert login.status_code == 403
    assert code(login) == "EMAIL_NOT_CONFIRMED"

    confirmed = client.post("/api/v1/auth/confirm-email", json={"email": NEW_USER["email"]})
    assert confirmed.status_code == 200
    assert confirmed.json()["data"] == {"emailConfirmed": True}

    logged_in = client.post(
        "/api/v1/auth/login",
        json={"email": NEW_USER["email"].upper(), "password": NEW_USER["password"]},
    )
    assert logged_in.status_code == 200
    assert logged_in.json()["data"]["role"] == "USER"

    # Вход включает сессию: профиль доступен по полученному id.
    headers = {"X-User-Id": logged_in.json()["data"]["id"]}
    assert client.get("/api/v1/account", headers=headers).status_code == 200


def test_register_duplicates(client):
    assert client.post("/api/v1/auth/register", json=NEW_USER).status_code == 201

    same_email = dict(NEW_USER, nickname="OtherNickname")
    response = client.post("/api/v1/auth/register", json=same_email)
    assert response.status_code == 409
    assert code(response) == "EMAIL_ALREADY_EXISTS"

    same_nickname = dict(NEW_USER, email="other@anime.example")
    response = client.post("/api/v1/auth/register", json=same_nickname)
    assert response.status_code == 409
    assert code(response) == "NICKNAME_ALREADY_EXISTS"


def test_register_validation_details(client):
    invalid_cases = [
        dict(NEW_USER, password="short1"),
        dict(NEW_USER, password="longpassword"),
        dict(NEW_USER, email="not-an-email"),
        dict(NEW_USER, nickname="a"),
        dict(NEW_USER, fullName="   "),
        {key: value for key, value in NEW_USER.items() if key != "fullName"},
        dict(NEW_USER, extraField="x"),
    ]
    for payload in invalid_cases:
        response = client.post("/api/v1/auth/register", json=payload)
        assert response.status_code == 400, response.text
        body = response.json()["error"]
        assert body["code"] == "VALIDATION_ERROR"
        assert body["details"]


def test_confirm_email_errors(client):
    client.post("/api/v1/auth/register", json=NEW_USER)
    assert client.post("/api/v1/auth/confirm-email", json={"email": NEW_USER["email"]}).status_code == 200

    repeated = client.post("/api/v1/auth/confirm-email", json={"email": NEW_USER["email"]})
    assert repeated.status_code == 409
    assert code(repeated) == "EMAIL_ALREADY_CONFIRMED"

    missing = client.post("/api/v1/auth/confirm-email", json={"email": "nobody@anime.example"})
    assert missing.status_code == 404
    assert code(missing) == "ACCOUNT_NOT_FOUND"

    malformed = client.post("/api/v1/auth/confirm-email", json={"email": "bad"})
    assert malformed.status_code == 400


def test_login_sets_session_and_returns_profile(client):
    # У Оператора после загрузки данных is_logged_in = false.
    inactive = {"X-User-Id": OPERATOR_ID}
    blocked = client.get("/api/v1/account", headers=inactive)
    assert blocked.status_code == 401
    assert code(blocked) == "SESSION_NOT_ACTIVE"

    response = client.post(
        "/api/v1/auth/login",
        json={"email": OPERATOR_EMAIL.upper(), "password": PASSWORD},
    )
    assert response.status_code == 200
    data = response.json()["data"]
    assert data["id"] == OPERATOR_ID
    assert data["role"] == "OPERATOR"
    assert "passwordHash" not in data

    profile = client.get("/api/v1/account", headers={"X-User-Id": data["id"]})
    assert profile.status_code == 200
    assert profile.json()["data"]["email"] == OPERATOR_EMAIL


def test_login_errors(client):
    wrong = client.post(
        "/api/v1/auth/login", json={"email": USER1_EMAIL, "password": "WrongPassword1"}
    )
    assert wrong.status_code == 401
    assert code(wrong) == "INVALID_CREDENTIALS"

    unknown = client.post(
        "/api/v1/auth/login", json={"email": "nobody@anime.example", "password": PASSWORD}
    )
    assert unknown.status_code == 401
    assert code(unknown) == "INVALID_CREDENTIALS"

    missing = client.post("/api/v1/auth/login", json={"email": USER1_EMAIL})
    assert missing.status_code == 400


def test_auth_methods_reject_active_session(client):
    active = {"X-User-Id": USER1_ID}
    requests = [
        ("/api/v1/auth/login", {"email": USER1_EMAIL, "password": PASSWORD}),
        ("/api/v1/auth/register", NEW_USER),
        ("/api/v1/auth/confirm-email", {"email": NEW_USER["email"]}),
        ("/api/v1/auth/password-reset", {"email": USER1_EMAIL, "newPassword": "Another123!"}),
    ]
    for path, payload in requests:
        response = client.post(path, json=payload, headers=active)
        assert response.status_code == 403, (path, response.text)
        assert code(response) == "ALREADY_AUTHENTICATED"


def test_password_reset_flow(client, auth):
    headers = auth(USER2_EMAIL)
    with_session = client.post(
        "/api/v1/auth/password-reset",
        json={"email": USER2_EMAIL, "newPassword": "Another123!"},
        headers=headers,
    )
    assert with_session.status_code == 403
    assert code(with_session) == "ALREADY_AUTHENTICATED"

    changed = client.post(
        "/api/v1/auth/password-reset",
        json={"email": USER2_EMAIL, "newPassword": "Another123!"},
    )
    assert changed.status_code == 200
    assert changed.json()["data"] == {"passwordChanged": True}

    # Смена пароля сбрасывает is_logged_in: старый X-User-Id больше не активен.
    after_reset = client.get("/api/v1/account", headers=headers)
    assert after_reset.status_code == 401
    assert code(after_reset) == "SESSION_NOT_ACTIVE"

    old = client.post("/api/v1/auth/login", json={"email": USER2_EMAIL, "password": PASSWORD})
    assert old.status_code == 401
    new = client.post(
        "/api/v1/auth/login", json={"email": USER2_EMAIL, "password": "Another123!"}
    )
    assert new.status_code == 200

    weak = client.post(
        "/api/v1/auth/password-reset", json={"email": USER2_EMAIL, "newPassword": "weak"}
    )
    assert weak.status_code == 400
    unknown = client.post(
        "/api/v1/auth/password-reset",
        json={"email": "nobody@anime.example", "newPassword": "Another123!"},
    )
    assert unknown.status_code == 404


def test_password_reset_requires_confirmed_email(client):
    client.post("/api/v1/auth/register", json=NEW_USER)
    response = client.post(
        "/api/v1/auth/password-reset",
        json={"email": NEW_USER["email"], "newPassword": "Another123!"},
    )
    assert response.status_code == 403
    assert code(response) == "EMAIL_NOT_CONFIRMED"


def test_logout_flow(client):
    headers = {"X-User-Id": USER1_ID}
    first = client.post("/api/v1/auth/logout", headers=headers)
    assert first.status_code == 200
    assert first.json()["data"] == {"loggedOut": True}

    second = client.post("/api/v1/auth/logout", headers=headers)
    assert second.status_code == 401
    assert code(second) == "SESSION_NOT_ACTIVE"

    no_header = client.post("/api/v1/auth/logout")
    assert no_header.status_code == 401
    assert code(no_header) == "UNAUTHORIZED"

    bad_uuid = client.post("/api/v1/auth/logout", headers={"X-User-Id": "not-a-uuid"})
    assert bad_uuid.status_code == 401
    unknown = client.post(
        "/api/v1/auth/logout", headers={"X-User-Id": "99999999-9999-4999-8999-999999999999"}
    )
    assert unknown.status_code == 401


def test_inactive_seed_account_cannot_logout(client):
    response = client.post("/api/v1/auth/logout", headers={"X-User-Id": OPERATOR_ID})
    assert response.status_code == 401
    assert code(response) == "SESSION_NOT_ACTIVE"


def test_account_get_and_patch(client):
    headers = {"X-User-Id": USER1_ID}
    profile = client.get("/api/v1/account", headers=headers)
    assert profile.status_code == 200
    data = profile.json()["data"]
    assert data["role"] == "USER"
    assert data["emailConfirmed"] is True
    assert "password_hash" not in data and "passwordHash" not in data

    updated = client.patch(
        "/api/v1/account",
        json={"nickname": "Kira_BY", "fullName": "Иванов Иван Сергеевич"},
        headers=headers,
    )
    assert updated.status_code == 200
    assert updated.json()["data"]["nickname"] == "Kira_BY"
    assert updated.json()["data"]["fullName"] == "Иванов Иван Сергеевич"

    only_name = client.patch("/api/v1/account", json={"fullName": "Иванов И. И."}, headers=headers)
    assert only_name.status_code == 200
    assert only_name.json()["data"]["nickname"] == "Kira_BY"

    duplicate = client.patch("/api/v1/account", json={"nickname": "Newbie99"}, headers=headers)
    assert duplicate.status_code == 409
    assert code(duplicate) == "NICKNAME_ALREADY_EXISTS"

    empty = client.patch("/api/v1/account", json={}, headers=headers)
    assert empty.status_code == 400
    assert code(empty) == "VALIDATION_ERROR"

    invalid_name = client.patch("/api/v1/account", json={"nickname": "Bad Name"}, headers=headers)
    assert invalid_name.status_code == 400

    empty_name = client.patch("/api/v1/account", json={"fullName": "   "}, headers=headers)
    assert empty_name.status_code == 400

    for forbidden in ("role", "email", "password"):
        response = client.patch(
            "/api/v1/account", json={forbidden: "x"}, headers=headers
        )
        assert response.status_code == 400
        assert code(response) == "UNSUPPORTED_FIELD"

    unknown_field = client.patch("/api/v1/account", json={"someField": "x"}, headers=headers)
    assert unknown_field.status_code == 400
    assert code(unknown_field) == "VALIDATION_ERROR"


def test_account_requires_valid_active_header(client):
    assert client.get("/api/v1/account").status_code == 401

    invalid = client.get("/api/v1/account", headers={"X-User-Id": "abc"})
    assert invalid.status_code == 401
    assert code(invalid) == "UNAUTHORIZED"

    unknown = client.get(
        "/api/v1/account", headers={"X-User-Id": "99999999-9999-4999-8999-999999999999"}
    )
    assert unknown.status_code == 401
    assert code(unknown) == "UNAUTHORIZED"

    inactive = client.get("/api/v1/account", headers={"X-User-Id": OPERATOR_ID})
    assert inactive.status_code == 401
    assert code(inactive) == "SESSION_NOT_ACTIVE"


def test_admin_login_works_with_seed_account(client):
    response = client.post(
        "/api/v1/auth/login", json={"email": ADMIN_EMAIL, "password": PASSWORD}
    )
    assert response.status_code == 200
    assert response.json()["data"]["role"] == "ADMIN"
