"""Тесты каталога аниме, справочников, студий и CRUD."""

from __future__ import annotations

from tests.support import (
    ADMIN_EMAIL,
    ANIME_DEATH_NOTE,
    ANIME_JUJUTSU,
    ANIME_LAIN,
    ANIME_PERFECT_BLUE,
    OPERATOR_EMAIL,
    STUDIO_MADHOUSE,
    STUDIO_MAPPA,
    STUDIO_TRIANGLE,
    USER1_EMAIL,
    VALID_ANIME,
)


def code(response) -> str:
    return response.json()["error"]["code"]


def test_dictionaries(client):
    response = client.get("/api/v1/dictionaries")
    assert response.status_code == 200
    data = response.json()["data"]
    assert len(data["genres"]) == 6
    assert {item["code"] for item in data["genres"]} == {
        "PSYCHOLOGICAL", "SCI_FI", "THRILLER", "DARK_FANTASY", "SUPERNATURAL", "ACTION"
    }
    assert data["types"] == ["TV", "MOVIE", "OVA"]
    assert data["seasons"] == ["WINTER", "SPRING", "SUMMER", "FALL"]
    assert data["releaseStatuses"] == ["ONGOING", "COMPLETED"]
    assert data["ageRatings"] == ["G", "PG", "PG_13", "R_17", "R_PLUS"]


def test_anime_list_default_and_card(client):
    response = client.get("/api/v1/anime")
    assert response.status_code == 200
    items = response.json()["data"]
    assert len(items) == 4
    assert [item["releaseYear"] for item in items] == [2026, 2006, 1998, 1997]
    for item in items:
        assert "myRating" not in item
        assert "commentsCount" not in item
        assert item["ratingCount"] >= 1
    lain = next(item for item in items if item["id"] == ANIME_LAIN)
    assert lain["ratingAverage"] == 8.5
    assert lain["ratingCount"] == 2
    assert lain["genres"] == ["PSYCHOLOGICAL", "SCI_FI"]

    card = client.get(f"/api/v1/anime/{ANIME_LAIN}", headers={"X-User-Id": "11111111-1111-4111-8111-111111111103"})
    assert card.status_code == 200
    data = card.json()["data"]
    assert data["ratingAverage"] == 8.5
    assert data["ratingCount"] == 2
    assert data["myRating"] == 9
    assert data["commentsCount"] == 2

    guest_card = client.get(f"/api/v1/anime/{ANIME_LAIN}")
    assert guest_card.status_code == 200
    assert guest_card.json()["data"]["myRating"] is None


def test_search_by_titles_and_escaping(client):
    response = client.get("/api/v1/anime", params={"search": "lain"})
    assert [item["id"] for item in response.json()["data"]] == [ANIME_LAIN]

    localized = client.get("/api/v1/anime", params={"search": "Тетрадь"})
    assert [item["id"] for item in localized.json()["data"]] == [ANIME_DEATH_NOTE]

    # Символы % и _ должны искаться буквально, а не как шаблон LIKE.
    assert client.get("/api/v1/anime", params={"search": "%"}).json()["data"] == []
    assert client.get("/api/v1/anime", params={"search": "_"}).json()["data"] == []


def test_genre_filter_is_logical_and(client):
    both = client.get(
        "/api/v1/anime", params=[("genres", "PSYCHOLOGICAL"), ("genres", "SCI_FI")]
    )
    assert [item["id"] for item in both.json()["data"]] == [ANIME_LAIN]

    psychological_thriller = client.get(
        "/api/v1/anime", params=[("genres", "PSYCHOLOGICAL"), ("genres", "THRILLER")]
    )
    assert [item["id"] for item in psychological_thriller.json()["data"]] == [ANIME_PERFECT_BLUE]

    invalid = client.get("/api/v1/anime", params={"genres": "NO_SUCH_GENRE"})
    assert invalid.status_code == 400
    assert code(invalid) == "INVALID_GENRE_CODE"


def test_catalog_filters(client):
    def ids(params):
        response = client.get("/api/v1/anime", params=params)
        assert response.status_code == 200, response.text
        return {item["id"] for item in response.json()["data"]}

    assert ids({"studioId": STUDIO_MADHOUSE}) == {ANIME_DEATH_NOTE, ANIME_PERFECT_BLUE}
    assert ids({"animeType": "MOVIE"}) == {ANIME_PERFECT_BLUE}
    assert ids({"yearFrom": 2000, "yearTo": 2010}) == {ANIME_DEATH_NOTE}
    assert ids({"season": "WINTER"}) == {ANIME_PERFECT_BLUE}
    assert ids({"releaseStatus": "ONGOING"}) == {ANIME_JUJUTSU}
    assert ids({"ageRating": "R_PLUS"}) == {ANIME_PERFECT_BLUE}
    assert ids({"director": "Кон"}) == {ANIME_PERFECT_BLUE}


def test_sorting_and_filter_validation(client):
    rating = client.get("/api/v1/anime", params={"sortBy": "rating_desc"})
    assert rating.status_code == 200
    assert rating.json()["data"][0]["id"] == ANIME_PERFECT_BLUE
    assert rating.json()["data"] == sorted(
        rating.json()["data"], key=lambda item: item["ratingAverage"], reverse=True
    )

    by_year_asc = client.get("/api/v1/anime", params={"sortBy": "releaseYear_asc"})
    assert by_year_asc.json()["data"][0]["releaseYear"] == 1997

    by_episodes = client.get("/api/v1/anime", params={"sortBy": "episodes_desc"})
    assert by_episodes.json()["data"][0]["episodesCount"] == 37

    invalid_sort = client.get("/api/v1/anime", params={"sortBy": "unknown"})
    assert invalid_sort.status_code == 400
    assert code(invalid_sort) == "INVALID_SORT_OPTION"

    invalid_years = client.get("/api/v1/anime", params={"yearFrom": 2010, "yearTo": 1990})
    assert invalid_years.status_code == 400
    assert code(invalid_years) == "VALIDATION_ERROR"

    invalid_type = client.get("/api/v1/anime", params={"animeType": "SERIES"})
    assert invalid_type.status_code == 400


def test_anime_detail_not_found_and_validation(client):
    missing = client.get("/api/v1/anime/99999999-9999-4999-8999-999999999999")
    assert missing.status_code == 404
    assert code(missing) == "ANIME_NOT_FOUND"

    invalid = client.get("/api/v1/anime/not-a-uuid")
    assert invalid.status_code == 400
    assert code(invalid) == "VALIDATION_ERROR"


def test_create_anime_by_operator(client, auth):
    headers = auth(OPERATOR_EMAIL)
    created = client.post("/api/v1/anime", json=VALID_ANIME, headers=headers)
    assert created.status_code == 201, created.text
    data = created.json()["data"]
    assert data["localizedTitle"] == "Ковбой Бибоп"
    assert data["genres"] == ["ACTION", "SCI_FI"]
    assert data["ratingAverage"] is None
    assert data["ratingCount"] == 0
    assert data["commentsCount"] == 0
    assert data["myRating"] is None

    found = client.get("/api/v1/anime", params={"search": "Бибоп"})
    assert len(found.json()["data"]) == 1

    user_denied = client.post("/api/v1/anime", json=VALID_ANIME, headers={"X-User-Id": "11111111-1111-4111-8111-111111111103"})
    assert user_denied.status_code == 403
    assert code(user_denied) == "FORBIDDEN"


def test_create_anime_validation(client, auth):
    headers = auth(OPERATOR_EMAIL)

    invalid_genre = client.post(
        "/api/v1/anime", json=dict(VALID_ANIME, genres=["UNKNOWN"]), headers=headers
    )
    assert invalid_genre.status_code == 400
    assert code(invalid_genre) == "INVALID_GENRE_CODE"

    unknown_studio = client.post(
        "/api/v1/anime",
        json=dict(VALID_ANIME, studioId="99999999-9999-4999-8999-999999999999"),
        headers=headers,
    )
    assert unknown_studio.status_code == 404
    assert code(unknown_studio) == "STUDIO_NOT_FOUND"

    completed_with_date = client.post(
        "/api/v1/anime", json=dict(VALID_ANIME, nextEpisodeDate="2026-12-01"), headers=headers
    )
    assert completed_with_date.status_code == 422
    assert code(completed_with_date) == "NEXT_EPISODE_DATE_INVALID"

    ongoing_without_date = client.post(
        "/api/v1/anime", json=dict(VALID_ANIME, releaseStatus="ONGOING"), headers=headers
    )
    assert ongoing_without_date.status_code == 422
    assert code(ongoing_without_date) == "NEXT_EPISODE_DATE_INVALID"

    invalid_fields = [
        dict(VALID_ANIME, episodesCount=0),
        dict(VALID_ANIME, releaseYear=1950),
        dict(VALID_ANIME, genres=[]),
        {key: value for key, value in VALID_ANIME.items() if key != "director"},
        dict(VALID_ANIME, extraField=1),
    ]
    for payload in invalid_fields:
        response = client.post("/api/v1/anime", json=payload, headers=headers)
        assert response.status_code == 400, response.text
        assert code(response) == "VALIDATION_ERROR"


def test_patch_anime_status_and_restrictions(client, auth):
    headers = auth(OPERATOR_EMAIL)
    changed = client.patch(
        f"/api/v1/anime/{ANIME_LAIN}",
        json={
            "localizedTitle": "Эксперименты Лэйн (ремастер)",
            "releaseStatus": "ONGOING",
            "nextEpisodeDate": "2026-12-25",
            "genres": ["SCI_FI"],
            "posterUrl": "https://cdn.anime.example/posters/lain-remaster.jpg",
        },
        headers=headers,
    )
    assert changed.status_code == 200, changed.text
    data = changed.json()["data"]
    assert data["releaseStatus"] == "ONGOING"
    assert data["nextEpisodeDate"] == "2026-12-25"
    assert data["genres"] == ["SCI_FI"]

    completed_without_clearing = client.patch(
        f"/api/v1/anime/{ANIME_LAIN}", json={"releaseStatus": "COMPLETED"}, headers=headers
    )
    assert completed_without_clearing.status_code == 422
    assert code(completed_without_clearing) == "NEXT_EPISODE_DATE_INVALID"

    completed = client.patch(
        f"/api/v1/anime/{ANIME_LAIN}",
        json={"releaseStatus": "COMPLETED", "nextEpisodeDate": None},
        headers=headers,
    )
    assert completed.status_code == 200
    assert completed.json()["data"]["nextEpisodeDate"] is None

    date_while_completed = client.patch(
        f"/api/v1/anime/{ANIME_LAIN}", json={"nextEpisodeDate": "2026-12-30"}, headers=headers
    )
    assert date_while_completed.status_code == 422

    empty = client.patch(f"/api/v1/anime/{ANIME_LAIN}", json={}, headers=headers)
    assert empty.status_code == 400
    assert code(empty) == "VALIDATION_ERROR"

    invalid_title = client.patch(
        f"/api/v1/anime/{ANIME_LAIN}", json={"localizedTitle": "   "}, headers=headers
    )
    assert invalid_title.status_code == 400

    missing = client.patch(
        "/api/v1/anime/99999999-9999-4999-8999-999999999999",
        json={"episodesCount": 2},
        headers=headers,
    )
    assert missing.status_code == 404
    assert code(missing) == "ANIME_NOT_FOUND"

    user_denied = client.patch(
        f"/api/v1/anime/{ANIME_LAIN}",
        json={"episodesCount": 2},
        headers={"X-User-Id": "11111111-1111-4111-8111-111111111103"},
    )
    assert user_denied.status_code == 403


def test_delete_anime_only_admin_and_cascade(client, auth):
    operator_headers = auth(OPERATOR_EMAIL)
    operator_delete = client.delete(f"/api/v1/anime/{ANIME_LAIN}", headers=operator_headers)
    assert operator_delete.status_code == 403
    assert code(operator_delete) == "FORBIDDEN"

    admin_headers = auth(ADMIN_EMAIL)
    deleted = client.delete(f"/api/v1/anime/{ANIME_LAIN}", headers=admin_headers)
    assert deleted.status_code == 200
    assert deleted.json()["data"]["deleted"] is True
    assert client.get(f"/api/v1/anime/{ANIME_LAIN}").status_code == 404

    # Каскадом удалены оценки и комментарии: у студии больше нет оценок.
    studio = client.get(f"/api/v1/studios/{STUDIO_TRIANGLE}").json()["data"]
    assert studio["animeCount"] == 0
    assert studio["ratingAverage"] is None
    assert studio["ratingCount"] == 0
    assert studio["animeIds"] == []

    missing = client.delete(
        "/api/v1/anime/99999999-9999-4999-8999-999999999999", headers=admin_headers
    )
    assert missing.status_code == 404
    assert code(missing) == "ANIME_NOT_FOUND"


def test_studios_list_and_card(client):
    listing = client.get("/api/v1/studios")
    assert listing.status_code == 200
    studios = listing.json()["data"]
    assert [studio["name"] for studio in studios] == ["Madhouse", "Triangle Staff", "MAPPA"]
    madhouse = next(studio for studio in studios if studio["id"] == STUDIO_MADHOUSE)
    assert madhouse["animeCount"] == 2
    assert madhouse["ratingAverage"] == 9.0
    assert madhouse["ratingCount"] == 2
    assert "animeIds" not in madhouse

    card = client.get(f"/api/v1/studios/{STUDIO_TRIANGLE}")
    assert card.status_code == 200
    data = card.json()["data"]
    assert data["animeIds"] == [ANIME_LAIN]
    assert data["ratingAverage"] == 8.5
    assert data["ratingCount"] == 2

    missing = client.get("/api/v1/studios/99999999-9999-4999-8999-999999999999")
    assert missing.status_code == 404
    assert code(missing) == "STUDIO_NOT_FOUND"


def test_studio_create_update_delete(client, auth):
    operator_headers = auth(OPERATOR_EMAIL)
    admin_headers = auth(ADMIN_EMAIL)

    created = client.post(
        "/api/v1/studios",
        json={"name": "Sunrise", "country": "Япония", "foundedYear": 1972, "description": "Студия Gundam"},
        headers=operator_headers,
    )
    assert created.status_code == 201, created.text
    data = created.json()["data"]
    assert data["name"] == "Sunrise"
    assert data["animeCount"] == 0
    assert data["ratingAverage"] is None
    assert data["animeIds"] == []
    studio_id = data["id"]

    duplicate = client.post(
        "/api/v1/studios", json={"name": "Sunrise"}, headers=operator_headers
    )
    assert duplicate.status_code == 409
    assert code(duplicate) == "STUDIO_ALREADY_EXISTS"

    updated = client.patch(
        f"/api/v1/studios/{studio_id}",
        json={"description": "Новое описание", "foundedYear": 1973},
        headers=operator_headers,
    )
    assert updated.status_code == 200
    assert updated.json()["data"]["description"] == "Новое описание"

    invalid = client.patch(
        f"/api/v1/studios/{studio_id}", json={"foundedYear": 1900}, headers=operator_headers
    )
    assert invalid.status_code == 400

    user_denied = client.post(
        "/api/v1/studios",
        json={"name": "User Studio"},
        headers={"X-User-Id": "11111111-1111-4111-8111-111111111103"},
    )
    assert user_denied.status_code == 403

    operator_delete = client.delete(f"/api/v1/studios/{studio_id}", headers=operator_headers)
    assert operator_delete.status_code == 403

    deleted = client.delete(f"/api/v1/studios/{studio_id}", headers=admin_headers)
    assert deleted.status_code == 200
    assert client.get(f"/api/v1/studios/{studio_id}").status_code == 404

    with_anime = client.delete(f"/api/v1/studios/{STUDIO_TRIANGLE}", headers=admin_headers)
    assert with_anime.status_code == 409
    assert code(with_anime) == "STUDIO_HAS_ANIME"

    missing = client.patch(
        "/api/v1/studios/99999999-9999-4999-8999-999999999999",
        json={"description": "x"},
        headers=operator_headers,
    )
    assert missing.status_code == 404

