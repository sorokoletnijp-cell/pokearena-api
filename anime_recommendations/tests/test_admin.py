"""Тесты администрирования Пользователей и Операторов."""

from __future__ import annotations

from tests.support import (
    ADMIN_EMAIL,
    ADMIN_ID,
    OPERATOR_EMAIL,
    OPERATOR_ID,
    PASSWORD,
    USER1_EMAIL,
    USER1_ID,
    USER2_EMAIL,
    USER2_ID,
)


def code(response) -> str:
    return response.json()["error"]["code"]


def test_user_list_role_filters(client, auth):
    operator = auth(OPERATOR_EMAIL)
    admin = auth(ADMIN_EMAIL)

    operator_all = client.get("/api/v1/users", headers=operator)
    assert operator_all.status_code == 200
    assert {item["id"] for item in operator_all.json()["data"]} == {USER1_ID, USER2_ID}

    operator_users = client.get("/api/v1/users", params={"role": "USER"}, headers=operator)
    assert operator_users.status_code == 200
    assert len(operator_users.json()["data"]) == 2

    operator_operators = client.get("/api/v1/users", params={"role": "OPERATOR"}, headers=operator)
    assert operator_operators.status_code == 403
    assert code(operator_operators) == "FORBIDDEN"

    invalid_filter = client.get("/api/v1/users", params={"role": "ADMIN"}, headers=operator)
    assert invalid_filter.status_code == 400
    assert code(invalid_filter) == "INVALID_ROLE_FILTER"

    admin_all = client.get("/api/v1/users", headers=admin)
    assert admin_all.status_code == 200
    assert {item["id"] for item in admin_all.json()["data"]} == {USER1_ID, USER2_ID, OPERATOR_ID}
    assert all(item["role"] in {"USER", "OPERATOR"} for item in admin_all.json()["data"])
    assert {item["id"] for item in client.get(
        "/api/v1/users", params={"role": "OPERATOR"}, headers=admin
    ).json()["data"]} == {OPERATOR_ID}

    guest = client.get("/api/v1/users")
    assert guest.status_code == 401
    user = client.get("/api/v1/users", headers={"X-User-Id": USER1_ID})
    assert user.status_code == 403


def test_get_one_user_role_restrictions(client, auth):
    operator = auth(OPERATOR_EMAIL)
    admin = auth(ADMIN_EMAIL)

    assert client.get(f"/api/v1/users/{USER1_ID}", headers=operator).status_code == 200

    self_operator = client.get(f"/api/v1/users/{OPERATOR_ID}", headers=operator)
    assert self_operator.status_code == 403
    assert code(self_operator) == "FORBIDDEN"

    admin_target = client.get(f"/api/v1/users/{ADMIN_ID}", headers=operator)
    assert admin_target.status_code == 403

    assert client.get(f"/api/v1/users/{OPERATOR_ID}", headers=admin).status_code == 200
    self_admin = client.get(f"/api/v1/users/{ADMIN_ID}", headers=admin)
    assert self_admin.status_code == 403

    missing = client.get(
        "/api/v1/users/99999999-9999-4999-8999-999999999999", headers=admin
    )
    assert missing.status_code == 404
    assert code(missing) == "ACCOUNT_NOT_FOUND"


def test_patch_user_by_operator_and_admin(client, auth):
    operator = auth(OPERATOR_EMAIL)
    admin = auth(ADMIN_EMAIL)

    updated_by_operator = client.patch(
        f"/api/v1/users/{USER2_ID}",
        json={"nickname": "ModeratedUser", "fullName": "Соколов Максим Игоревич"},
        headers=operator,
    )
    assert updated_by_operator.status_code == 200, updated_by_operator.text
    data = updated_by_operator.json()["data"]
    assert data["nickname"] == "ModeratedUser"
    assert data["role"] == "USER"
    assert data["email"] == USER2_EMAIL

    operator_target = client.patch(
        f"/api/v1/users/{OPERATOR_ID}", json={"nickname": "Hacked"}, headers=operator
    )
    assert operator_target.status_code == 403

    updated_by_admin = client.patch(
        f"/api/v1/users/{OPERATOR_ID}", json={"fullName": "Куприянов А.О."}, headers=admin
    )
    assert updated_by_admin.status_code == 200
    assert updated_by_admin.json()["data"]["role"] == "OPERATOR"

    admin_target = client.patch(
        f"/api/v1/users/{ADMIN_ID}", json={"fullName": "Новое имя"}, headers=admin
    )
    assert admin_target.status_code == 403

    user_denied = client.patch(
        f"/api/v1/users/{USER2_ID}", json={"nickname": "HackedUser"},
        headers={"X-User-Id": USER1_ID},
    )
    assert user_denied.status_code == 403


def test_patch_user_validation_and_conflicts(client, auth):
    admin = auth(ADMIN_EMAIL)

    for forbidden in ("role", "email", "password"):
        response = client.patch(
            f"/api/v1/users/{USER1_ID}", json={forbidden: "x"}, headers=admin
        )
        assert response.status_code == 400
        assert code(response) == "UNSUPPORTED_FIELD"

    empty = client.patch(f"/api/v1/users/{USER1_ID}", json={}, headers=admin)
    assert empty.status_code == 400

    duplicate = client.patch(
        f"/api/v1/users/{USER1_ID}", json={"nickname": "Newbie99"}, headers=admin
    )
    assert duplicate.status_code == 409
    assert code(duplicate) == "NICKNAME_ALREADY_EXISTS"

    missing = client.patch(
        "/api/v1/users/99999999-9999-4999-8999-999999999999",
        json={"nickname": "GhostUser"},
        headers=admin,
    )
    assert missing.status_code == 404
    assert code(missing) == "ACCOUNT_NOT_FOUND"


def test_create_operator_and_login(client, auth):
    admin = auth(ADMIN_EMAIL)
    payload = {
        "email": "moderator2@anime.example",
        "password": "Oper12345!",
        "nickname": "Mod_Alex",
        "fullName": "Петров Алексей Викторович",
    }
    created = client.post("/api/v1/operators", json=payload, headers=admin)
    assert created.status_code == 201, created.text
    data = created.json()["data"]
    assert data["role"] == "OPERATOR"
    assert data["emailConfirmed"] is True
    assert data["createdAt"]
    new_id = data["id"]

    # Созданный Оператор должен войти сам (is_logged_in = false).
    before_login = client.get("/api/v1/account", headers={"X-User-Id": new_id})
    assert before_login.status_code == 401
    assert code(before_login) == "SESSION_NOT_ACTIVE"

    login = client.post(
        "/api/v1/auth/login", json={"email": payload["email"], "password": payload["password"]}
    )
    assert login.status_code == 200
    assert login.json()["data"]["role"] == "OPERATOR"

    duplicate_email = client.post(
        "/api/v1/operators", json=dict(payload, nickname="AnotherMod"), headers=admin
    )
    assert duplicate_email.status_code == 409
    assert code(duplicate_email) == "EMAIL_ALREADY_EXISTS"

    duplicate_nickname = client.post(
        "/api/v1/operators", json=dict(payload, email="another@anime.example"), headers=admin
    )
    assert duplicate_nickname.status_code == 409
    assert code(duplicate_nickname) == "NICKNAME_ALREADY_EXISTS"

    weak = client.post(
        "/api/v1/operators", json=dict(payload, email="weak@anime.example", password="weak"), headers=admin
    )
    assert weak.status_code == 400

    operator = auth(OPERATOR_EMAIL)
    denied = client.post("/api/v1/operators", json=dict(payload, email="no@anime.example"), headers=operator)
    assert denied.status_code == 403
    assert code(denied) == "FORBIDDEN"


def test_delete_operator_only_admin(client, auth):
    admin = auth(ADMIN_EMAIL)
    operator = auth(OPERATOR_EMAIL)

    operator_denied = client.delete(f"/api/v1/operators/{OPERATOR_ID}", headers=operator)
    assert operator_denied.status_code == 403

    deleted = client.delete(f"/api/v1/operators/{OPERATOR_ID}", headers=admin)
    assert deleted.status_code == 200
    assert deleted.json()["data"]["deleted"] is True

    login_after = client.post(
        "/api/v1/auth/login", json={"email": OPERATOR_EMAIL, "password": PASSWORD}
    )
    assert login_after.status_code == 401

    old_header = client.get("/api/v1/users", headers=operator)
    assert old_header.status_code == 401
    assert code(old_header) == "UNAUTHORIZED"

    # Нельзя удалить пользователя или администратора через /operators.
    user_target = client.delete(f"/api/v1/operators/{USER2_ID}", headers=admin)
    assert user_target.status_code == 404
    assert code(user_target) == "ACCOUNT_NOT_FOUND"
    assert client.delete(f"/api/v1/operators/{ADMIN_ID}", headers=admin).status_code == 404


def test_users_endpoints_require_active_session(client):
    # OPERATOR_ID после загрузки данных не вошедший.
    response = client.get("/api/v1/users", headers={"X-User-Id": OPERATOR_ID})
    assert response.status_code == 401
    assert code(response) == "SESSION_NOT_ACTIVE"

    invalid = client.get("/api/v1/users", headers={"X-User-Id": "bad"})
    assert invalid.status_code == 401

    no_header = client.get("/api/v1/users")
    assert no_header.status_code == 401
    assert code(no_header) == "UNAUTHORIZED"

