"""Константы тестовых данных и вспомогательные действия."""

from __future__ import annotations


PASSWORD = "User12345!"

ADMIN_ID = "11111111-1111-4111-8111-111111111101"
OPERATOR_ID = "11111111-1111-4111-8111-111111111102"
USER1_ID = "11111111-1111-4111-8111-111111111103"
USER2_ID = "11111111-1111-4111-8111-111111111104"

ADMIN_EMAIL = "admin@anime.example"
OPERATOR_EMAIL = "operator@anime.example"
USER1_EMAIL = "user1@anime.example"
USER2_EMAIL = "user2@anime.example"

STUDIO_TRIANGLE = "22222222-2222-4222-8222-222222222201"
STUDIO_MADHOUSE = "22222222-2222-4222-8222-222222222202"
STUDIO_MAPPA = "22222222-2222-4222-8222-222222222203"

ANIME_LAIN = "33333333-3333-4333-8333-333333333301"
ANIME_DEATH_NOTE = "33333333-3333-4333-8333-333333333302"
ANIME_PERFECT_BLUE = "33333333-3333-4333-8333-333333333303"
ANIME_JUJUTSU = "33333333-3333-4333-8333-333333333304"

COMMENT_USER1_LAIN = "77777777-7777-4777-8777-777777777701"
COMMENT_USER2_LAIN = "77777777-7777-4777-8777-777777777702"
COMMENT_DEATH_NOTE = "77777777-7777-4777-8777-777777777703"


def login(client, email: str, password: str = PASSWORD) -> dict[str, str]:
    """Входит под тестовой учётной записью и возвращает заголовок X-User-Id."""

    response = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200, response.text
    return {"X-User-Id": response.json()["data"]["id"]}


VALID_ANIME = {
    "studioId": STUDIO_MAPPA,
    "originalTitle": "Cowboy Bebop",
    "localizedTitle": "Ковбой Бибоп",
    "posterUrl": "https://cdn.anime.example/posters/bebop.jpg",
    "genres": ["ACTION", "SCI_FI"],
    "animeType": "TV",
    "releaseYear": 1998,
    "season": "SPRING",
    "director": "Синъитиро Ватанабэ",
    "episodesCount": 26,
    "releaseStatus": "COMPLETED",
    "nextEpisodeDate": None,
    "ageRating": "R_17",
}

