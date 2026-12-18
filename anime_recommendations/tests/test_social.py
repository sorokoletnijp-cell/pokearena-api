"""Тесты оценок, пересчёта рейтингов и комментариев."""

from __future__ import annotations

from tests.support import (
    ADMIN_EMAIL,
    ANIME_DEATH_NOTE,
    ANIME_JUJUTSU,
    ANIME_LAIN,
    COMMENT_DEATH_NOTE,
    COMMENT_USER1_LAIN,
    COMMENT_USER2_LAIN,
    OPERATOR_EMAIL,
    USER1_EMAIL,
    USER2_EMAIL,
)


def code(response) -> str:
    return response.json()["error"]["code"]


def test_rating_upsert_and_recalculation(client, auth):
    user1 = auth(USER1_EMAIL)
    updated = client.put(
        f"/api/v1/anime/{ANIME_DEATH_NOTE}/rating", json={"value": 10}, headers=user1
    )
    assert updated.status_code == 200, updated.text
    data = updated.json()["data"]
    assert data["value"] == 10
    assert data["ratingAverage"] == 10.0
    assert data["ratingCount"] == 1
    # Madhouse: Death Note 10 и Perfect Blue 10.
    assert data["studioRatingAverage"] == 10.0
    assert data["studioRatingCount"] == 2

    changed = client.put(
        f"/api/v1/anime/{ANIME_DEATH_NOTE}/rating", json={"value": 7}, headers=user1
    )
    data = changed.json()["data"]
    assert data["ratingAverage"] == 7.0
    assert data["ratingCount"] == 1  # повторная оценка не создала вторую строку
    assert data["studioRatingAverage"] == 8.5

    user2 = auth(USER2_EMAIL)
    added = client.put(
        f"/api/v1/anime/{ANIME_DEATH_NOTE}/rating", json={"value": 6}, headers=user2
    )
    data = added.json()["data"]
    assert data["ratingAverage"] == 6.5
    assert data["ratingCount"] == 2
    assert data["studioRatingAverage"] == 7.67  # (7 + 6 + 10) / 3
    assert data["studioRatingCount"] == 3

    removed = client.delete(f"/api/v1/anime/{ANIME_DEATH_NOTE}/rating", headers=user2)
    assert removed.status_code == 200
    data = removed.json()["data"]
    assert data["deleted"] is True
    assert data["ratingAverage"] == 7.0
    assert data["ratingCount"] == 1
    assert data["studioRatingAverage"] == 8.5

    last_removed = client.delete(f"/api/v1/anime/{ANIME_DEATH_NOTE}/rating", headers=user1)
    data = last_removed.json()["data"]
    assert data["ratingAverage"] is None
    assert data["ratingCount"] == 0
    # У Madhouse осталась только оценка Perfect Blue.
    assert data["studioRatingAverage"] == 10.0
    assert data["studioRatingCount"] == 1

    again = client.delete(f"/api/v1/anime/{ANIME_DEATH_NOTE}/rating", headers=user1)
    assert again.status_code == 404
    assert code(again) == "RATING_NOT_FOUND"


def test_rating_is_user_only_and_validation(client, auth):
    user1 = auth(USER1_EMAIL)
    operator = auth(OPERATOR_EMAIL)
    admin = auth(ADMIN_EMAIL)

    assert client.put(
        f"/api/v1/anime/{ANIME_LAIN}/rating", json={"value": 5}
    ).status_code == 401

    for headers in (operator, admin):
        response = client.put(
            f"/api/v1/anime/{ANIME_LAIN}/rating", json={"value": 5}, headers=headers
        )
        assert response.status_code == 403
        assert code(response) == "FORBIDDEN"

    invalid_values = [0, 11, "9", 9.0, None, True]
    for value in invalid_values:
        response = client.put(
            f"/api/v1/anime/{ANIME_LAIN}/rating", json={"value": value}, headers=user1
        )
        assert response.status_code == 400, (value, response.text)
        assert code(response) == "VALIDATION_ERROR"

    missing_body = client.put(f"/api/v1/anime/{ANIME_LAIN}/rating", headers=user1)
    assert missing_body.status_code == 400

    missing_anime = client.put(
        "/api/v1/anime/99999999-9999-4999-8999-999999999999/rating",
        json={"value": 5},
        headers=user1,
    )
    assert missing_anime.status_code == 404
    assert code(missing_anime) == "ANIME_NOT_FOUND"


def test_comments_list_sorting_and_is_own(client, auth):
    response = client.get(f"/api/v1/anime/{ANIME_LAIN}/comments")
    assert response.status_code == 200
    comments = response.json()["data"]
    assert [comment["id"] for comment in comments] == [COMMENT_USER2_LAIN, COMMENT_USER1_LAIN]
    assert all(comment["isOwn"] is False for comment in comments)

    ascending = client.get(
        f"/api/v1/anime/{ANIME_LAIN}/comments", params={"sortBy": "createdAt_asc"}
    ).json()["data"]
    assert [comment["id"] for comment in ascending] == [COMMENT_USER1_LAIN, COMMENT_USER2_LAIN]

    user2 = auth(USER2_EMAIL)
    signed_in = client.get(f"/api/v1/anime/{ANIME_LAIN}/comments", headers=user2).json()["data"]
    assert next(comment for comment in signed_in if comment["id"] == COMMENT_USER2_LAIN)["isOwn"] is True
    assert next(comment for comment in signed_in if comment["id"] == COMMENT_USER1_LAIN)["isOwn"] is False

    invalid_sort = client.get(
        f"/api/v1/anime/{ANIME_LAIN}/comments", params={"sortBy": "bad"}
    )
    assert invalid_sort.status_code == 400
    assert code(invalid_sort) == "INVALID_SORT_OPTION"

    missing = client.get(
        "/api/v1/anime/99999999-9999-4999-8999-999999999999/comments"
    )
    assert missing.status_code == 404
    assert code(missing) == "ANIME_NOT_FOUND"


def test_comment_create_and_validation(client, auth):
    user1 = auth(USER1_EMAIL)
    operator = auth(OPERATOR_EMAIL)

    created = client.post(
        f"/api/v1/anime/{ANIME_LAIN}/comments",
        json={"body": "  Пересматриваю каждый год.  "},
        headers=user1,
    )
    assert created.status_code == 201, created.text
    data = created.json()["data"]
    assert data["body"] == "Пересматриваю каждый год."
    assert data["isOwn"] is True
    assert data["nickname"] == "Kira_Minsk"
    assert data["accountId"] == user1["X-User-Id"]

    card = client.get(f"/api/v1/anime/{ANIME_LAIN}").json()["data"]
    assert card["commentsCount"] == 3

    for payload in ({"body": ""}, {"body": "   "}, {"body": "x" * 2001}, {"body": "ok", "x": 1}):
        response = client.post(
            f"/api/v1/anime/{ANIME_LAIN}/comments", json=payload, headers=user1
        )
        assert response.status_code == 400, response.text

    guest = client.post(f"/api/v1/anime/{ANIME_LAIN}/comments", json={"body": "guest"})
    assert guest.status_code == 401

    operator_denied = client.post(
        f"/api/v1/anime/{ANIME_LAIN}/comments", json={"body": "moderator"}, headers=operator
    )
    assert operator_denied.status_code == 403

    missing = client.post(
        "/api/v1/anime/99999999-9999-4999-8999-999999999999/comments",
        json={"body": "text"},
        headers=user1,
    )
    assert missing.status_code == 404
    assert code(missing) == "ANIME_NOT_FOUND"


def test_comment_update_only_author(client, auth):
    user1 = auth(USER1_EMAIL)
    user2 = auth(USER2_EMAIL)
    operator = auth(OPERATOR_EMAIL)

    updated = client.patch(
        f"/api/v1/comments/{COMMENT_USER1_LAIN}",
        json={"body": "Исправленный текст комментария."},
        headers=user1,
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["data"]["body"] == "Исправленный текст комментария."
    assert updated.json()["data"]["isOwn"] is True

    foreign = client.patch(
        f"/api/v1/comments/{COMMENT_USER1_LAIN}",
        json={"body": "Чужой текст"},
        headers=user2,
    )
    assert foreign.status_code == 403
    assert code(foreign) == "FORBIDDEN"

    operator_denied = client.patch(
        f"/api/v1/comments/{COMMENT_USER1_LAIN}",
        json={"body": "Модератор"},
        headers=operator,
    )
    assert operator_denied.status_code == 403

    invalid = client.patch(
        f"/api/v1/comments/{COMMENT_USER1_LAIN}", json={"body": ""}, headers=user1
    )
    assert invalid.status_code == 400

    missing = client.patch(
        "/api/v1/comments/99999999-9999-4999-8999-999999999999",
        json={"body": "text"},
        headers=user1,
    )
    assert missing.status_code == 404
    assert code(missing) == "COMMENT_NOT_FOUND"


def test_comment_delete_permissions(client, auth):
    user1 = auth(USER1_EMAIL)
    user2 = auth(USER2_EMAIL)
    operator = auth(OPERATOR_EMAIL)
    admin = auth(ADMIN_EMAIL)

    foreign = client.delete(f"/api/v1/comments/{COMMENT_USER1_LAIN}", headers=user2)
    assert foreign.status_code == 403
    assert code(foreign) == "FORBIDDEN"

    owner = client.delete(f"/api/v1/comments/{COMMENT_USER1_LAIN}", headers=user1)
    assert owner.status_code == 200
    assert owner.json()["data"]["deleted"] is True

    operator_moderation = client.delete(f"/api/v1/comments/{COMMENT_USER2_LAIN}", headers=operator)
    assert operator_moderation.status_code == 200

    admin_moderation = client.delete(f"/api/v1/comments/{COMMENT_DEATH_NOTE}", headers=admin)
    assert admin_moderation.status_code == 200

    again = client.delete(f"/api/v1/comments/{COMMENT_USER1_LAIN}", headers=user1)
    assert again.status_code == 404
    assert code(again) == "COMMENT_NOT_FOUND"

    guest = client.delete(f"/api/v1/comments/{COMMENT_USER2_LAIN}")
    assert guest.status_code == 401

