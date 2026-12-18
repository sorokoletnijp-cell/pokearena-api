"""Общие функции маршрутов: преобразование строк БД и проверка PATCH-полей."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from ..errors import ApiError, validation_error
from ..schemas import AccountUpdateRequest


UNSUPPORTED_ACCOUNT_FIELDS = {"role", "email", "password"}


def account_profile(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": row["id"],
        "email": row["email"],
        "nickname": row["nickname"],
        "fullName": row["full_name"],
        "role": row["role"],
        "emailConfirmed": row["email_confirmed"],
    }


def account_admin(row: dict[str, Any]) -> dict[str, Any]:
    return {
        **account_profile(row),
        "createdAt": row["created_at"],
    }


def account_changes(payload: AccountUpdateRequest) -> dict[str, str]:
    """Проверяет PATCH никнейма/ФИО и возвращает только изменённые поля.

    role/email/password являются известными, но запрещёнными полями и дают
    UNSUPPORTED_FIELD. Прочие лишние поля — обычная ошибка валидации.
    """

    extras = set((payload.model_extra or {}).keys())
    unsupported = sorted(extras & UNSUPPORTED_ACCOUNT_FIELDS)
    if unsupported:
        raise ApiError(
            400,
            "UNSUPPORTED_FIELD",
            "Через PATCH можно изменить только nickname и fullName",
            [{"field": field, "message": "Поле недоступно через этот метод"} for field in unsupported],
        )
    unknown = sorted(extras - UNSUPPORTED_ACCOUNT_FIELDS)
    if unknown:
        raise ApiError(
            400,
            "VALIDATION_ERROR",
            "Переданы неизвестные поля",
            [{"field": field, "message": "Неизвестное поле"} for field in unknown],
        )

    changes: dict[str, str] = {}
    for name in ("nickname", "fullName"):
        if name in payload.model_fields_set:
            value = getattr(payload, name)
            if value is None:
                raise validation_error("Поле не может быть пустым", **{name: "Ожидается непустая строка"})
            changes[name] = value
    if not changes:
        raise validation_error("Нужно передать хотя бы одно поле: nickname или fullName")
    return changes


def ensure_nickname_free(conn: Any, nickname: str, exclude_id: UUID | None = None) -> None:
    if exclude_id is None:
        row = conn.execute(
            "SELECT id FROM anime.accounts WHERE nickname = %s", (nickname,)
        ).fetchone()
    else:
        row = conn.execute(
            "SELECT id FROM anime.accounts WHERE nickname = %s AND id <> %s",
            (nickname, exclude_id),
        ).fetchone()
    if row:
        raise ApiError(409, "NICKNAME_ALREADY_EXISTS", "Указанный никнейм уже используется другой учётной записью")


def like_pattern(value: str) -> str:
    """Экранирует спецсимволы шаблона LIKE, чтобы поиск был поиском подстроки.

    В качестве escape-символа используется ``~``, поэтому он тоже удваивается.
    """

    escaped = value.replace("~", "~~").replace("%", "~%").replace("_", "~_")
    return f"%{escaped}%"


def rating_stats(conn: Any, anime_id: UUID) -> dict[str, Any] | None:
    return conn.execute(
        """
        SELECT ar.rating_average,
               COALESCE(ar.rating_count, 0) AS rating_count,
               sr.rating_average AS studio_rating_average,
               COALESCE(sr.rating_count, 0) AS studio_rating_count
        FROM anime.anime a
        LEFT JOIN anime.v_anime_ratings ar ON ar.anime_id = a.id
        LEFT JOIN anime.v_studio_ratings sr ON sr.studio_id = a.studio_id
        WHERE a.id = %s
        """,
        (anime_id,),
    ).fetchone()


def anime_item(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": row["id"],
        "originalTitle": row["original_title"],
        "localizedTitle": row["localized_title"],
        "posterUrl": row["poster_url"],
        "studioId": row["studio_id"],
        "genres": row["genres"],
        "animeType": row["anime_type"],
        "releaseYear": row["release_year"],
        "season": row["season"],
        "director": row["director"],
        "episodesCount": row["episodes_count"],
        "releaseStatus": row["release_status"],
        "nextEpisodeDate": row["next_episode_date"],
        "ageRating": row["age_rating"],
        "ratingAverage": row["rating_average"],
        "ratingCount": row["rating_count"],
    }
