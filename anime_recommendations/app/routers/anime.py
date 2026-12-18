"""Каталог аниме: список с поиском и фильтрами, карточка, CRUD."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request

from ..access import allow_roles, public
from ..db import get_connection
from ..deps import optional_account, optional_user_header, require_user_header
from ..errors import ApiError, validation_error
from ..schemas import (
    AgeRating,
    AnimeCreateRequest,
    AnimeDetailData,
    AnimeEnvelope,
    AnimeListData,
    AnimeListEnvelope,
    AnimeType,
    AnimeUpdateRequest,
    DeletedData,
    Envelope,
    ErrorEnvelope,
    ReleaseStatus,
    Season,
)
from .common import anime_item, like_pattern


router = APIRouter(prefix="/api/v1/anime", tags=["Аниме"])


SORT_EXPRESSIONS = {
    "releaseYear_desc": "a.release_year DESC, a.localized_title ASC, a.id ASC",
    "releaseYear_asc": "a.release_year ASC, a.localized_title ASC, a.id ASC",
    "title_asc": "a.localized_title ASC, a.id ASC",
    "episodes_desc": "a.episodes_count DESC, a.localized_title ASC, a.id ASC",
    "rating_desc": "ar.rating_average DESC NULLS LAST, a.localized_title ASC, a.id ASC",
}


ANIME_SELECT = """
    SELECT a.id,
           a.original_title,
           a.localized_title,
           a.poster_url,
           a.studio_id,
           COALESCE(
               (SELECT array_agg(ag.genre_code ORDER BY ag.genre_code)
                FROM anime.anime_genres ag WHERE ag.anime_id = a.id),
               ARRAY[]::varchar[]
           ) AS genres,
           a.anime_type,
           a.release_year,
           a.season,
           a.director,
           a.episodes_count,
           a.release_status,
           a.next_episode_date,
           a.age_rating,
           ar.rating_average,
           COALESCE(ar.rating_count, 0) AS rating_count
    FROM anime.anime a
    LEFT JOIN anime.v_anime_ratings ar ON ar.anime_id = a.id
"""


def _unique_genres(genres: list[str]) -> list[str]:
    return list(dict.fromkeys(genres))


def _validate_genres(conn: Any, genres: list[str]) -> list[str]:
    unique = _unique_genres(genres)
    if not unique:
        raise validation_error("Нужно указать хотя бы один жанр", genres="Список жанров не может быть пустым")
    found = conn.execute(
        "SELECT COUNT(*) AS amount FROM anime.genres WHERE code = ANY(%s)", (unique,)
    ).fetchone()["amount"]
    if found != len(unique):
        existing = {
            row["code"]
            for row in conn.execute(
                "SELECT code FROM anime.genres WHERE code = ANY(%s)", (unique,)
            ).fetchall()
        }
        unknown = [code for code in unique if code not in existing]
        raise ApiError(
            400,
            "INVALID_GENRE_CODE",
            "Код жанра отсутствует в справочнике genres",
            [{"field": "genres", "message": f"Неизвестный код жанра: {code}"} for code in unknown],
        )
    return unique


def _validate_next_episode(status: str, next_date: Any) -> None:
    if status == "ONGOING" and next_date is None:
        raise ApiError(
            422,
            "NEXT_EPISODE_DATE_INVALID",
            "Для статуса ONGOING дата следующей серии обязательна",
            [{"field": "nextEpisodeDate", "message": "Укажите дату следующей серии"}],
        )
    if status == "COMPLETED" and next_date is not None:
        raise ApiError(
            422,
            "NEXT_EPISODE_DATE_INVALID",
            "Для статуса COMPLETED дата следующей серии должна быть null",
            [{"field": "nextEpisodeDate", "message": "Для завершённого тайтла дата должна быть null"}],
        )


def _detail_row(conn: Any, anime_id: UUID, account_id: UUID | None) -> dict[str, Any] | None:
    return conn.execute(
        """
        SELECT a.id, a.original_title, a.localized_title, a.poster_url, a.studio_id,
               COALESCE(
                   (SELECT array_agg(ag.genre_code ORDER BY ag.genre_code)
                    FROM anime.anime_genres ag WHERE ag.anime_id = a.id),
                   ARRAY[]::varchar[]
               ) AS genres,
               a.anime_type, a.release_year, a.season, a.director, a.episodes_count,
               a.release_status, a.next_episode_date, a.age_rating,
               ar.rating_average, COALESCE(ar.rating_count, 0) AS rating_count,
               (SELECT r.value FROM anime.ratings r
                WHERE r.anime_id = a.id AND r.account_id = %s) AS my_rating,
               (SELECT COUNT(*)::integer FROM anime.comments c WHERE c.anime_id = a.id) AS comments_count
        FROM anime.anime a
        LEFT JOIN anime.v_anime_ratings ar ON ar.anime_id = a.id
        WHERE a.id = %s
        """,
        (account_id, anime_id),
    ).fetchone()


def _detail_payload(conn: Any, anime_id: UUID, account: dict[str, Any] | None) -> dict[str, Any]:
    row = _detail_row(conn, anime_id, account["id"] if account else None)
    if row is None:
        raise ApiError(404, "ANIME_NOT_FOUND", "Аниме с указанным ID не найдено")
    item = anime_item(row)
    item["myRating"] = row["my_rating"]
    item["commentsCount"] = row["comments_count"]
    return item


@router.get(
    "",
    response_model=AnimeListEnvelope,
    summary="Список аниме с поиском, фильтрацией и сортировкой",
    description=(
        "Доступно всем ролям. Поддерживает поиск по оригинальному и локализованному "
        "названию, фильтры, повторяемый genres (логическое И) и сортировку. "
        "В элементы списка не входят myRating и commentsCount."
    ),
    responses={400: {"model": ErrorEnvelope, "description": "VALIDATION_ERROR, INVALID_SORT_OPTION, INVALID_GENRE_CODE"}},
)
@public
def list_anime(
    request: Request,
    search: str | None = Query(default=None, max_length=250, description="Подстрока названия"),
    genres: list[str] | None = Query(default=None, description="Коды жанров; можно повторять"),
    studio_id: UUID | None = Query(default=None, alias="studioId"),
    anime_type: AnimeType | None = Query(default=None, alias="animeType"),
    year_from: int | None = Query(default=None, alias="yearFrom", ge=1960, le=2100),
    year_to: int | None = Query(default=None, alias="yearTo", ge=1960, le=2100),
    season: Season | None = Query(default=None),
    release_status: ReleaseStatus | None = Query(default=None, alias="releaseStatus"),
    age_rating: AgeRating | None = Query(default=None, alias="ageRating"),
    director: str | None = Query(default=None, max_length=150),
    sort_by: str = Query(default="releaseYear_desc", alias="sortBy"),
) -> dict:
    if year_from is not None and year_to is not None and year_from > year_to:
        raise validation_error("Нижняя граница года больше верхней", yearFrom="yearFrom не может быть больше yearTo")
    if sort_by not in SORT_EXPRESSIONS:
        raise ApiError(
            400,
            "INVALID_SORT_OPTION",
            "Значение sortBy вне списка допустимых",
            [{"field": "sortBy", "message": "Допустимо: " + ", ".join(SORT_EXPRESSIONS)}],
        )

    with get_connection(request.app.state.settings) as conn:
        filters: list[str] = []
        params: list[Any] = []
        if search:
            pattern = like_pattern(search.strip())
            filters.append(
                "(a.original_title ILIKE %s ESCAPE '~' OR a.localized_title ILIKE %s ESCAPE '~')"
            )
            params.extend([pattern, pattern])
        if genres:
            unique_genres = _validate_genres(conn, genres)
            filters.append(
                """(SELECT COUNT(DISTINCT ag.genre_code)
                    FROM anime.anime_genres ag
                    WHERE ag.anime_id = a.id AND ag.genre_code = ANY(%s)) = %s"""
            )
            params.extend([unique_genres, len(unique_genres)])
        if studio_id is not None:
            filters.append("a.studio_id = %s")
            params.append(studio_id)
        if anime_type is not None:
            filters.append("a.anime_type = %s")
            params.append(anime_type)
        if year_from is not None:
            filters.append("a.release_year >= %s")
            params.append(year_from)
        if year_to is not None:
            filters.append("a.release_year <= %s")
            params.append(year_to)
        if season is not None:
            filters.append("a.season = %s")
            params.append(season)
        if release_status is not None:
            filters.append("a.release_status = %s")
            params.append(release_status)
        if age_rating is not None:
            filters.append("a.age_rating = %s")
            params.append(age_rating)
        if director:
            filters.append("a.director ILIKE %s ESCAPE '~'")
            params.append(like_pattern(director.strip()))

        sql = ANIME_SELECT
        if filters:
            sql += " WHERE " + " AND ".join(filters)
        sql += " ORDER BY " + SORT_EXPRESSIONS[sort_by]
        rows = conn.execute(sql, params).fetchall()
    return {"data": [anime_item(row) for row in rows]}


@router.get(
    "/{anime_id}",
    response_model=AnimeEnvelope,
    summary="Карточка аниме",
    description=(
        "Дополнительно содержит средний рейтинг, число оценок, myRating текущего "
        "пользователя (при переданном X-User-Id) и commentsCount."
    ),
    responses={404: {"model": ErrorEnvelope, "description": "ANIME_NOT_FOUND"}},
    dependencies=[Depends(optional_user_header)],
)
@public
def get_anime(anime_id: UUID, request: Request) -> dict:
    with get_connection(request.app.state.settings) as conn:
        data = _detail_payload(conn, anime_id, optional_account(request))
    return {"data": data}


@router.post(
    "",
    status_code=201,
    response_model=AnimeEnvelope,
    summary="Создание аниме",
    description="Доступно Оператору и Администратору. Жанры проверяются по справочнику.",
    responses={
        400: {"model": ErrorEnvelope, "description": "VALIDATION_ERROR, INVALID_GENRE_CODE"},
        404: {"model": ErrorEnvelope, "description": "STUDIO_NOT_FOUND"},
        422: {"model": ErrorEnvelope, "description": "NEXT_EPISODE_DATE_INVALID"},
    },
    dependencies=[Depends(require_user_header)],
)
@allow_roles("OPERATOR", "ADMIN")
def create_anime(payload: AnimeCreateRequest, request: Request) -> dict:
    _validate_next_episode(payload.releaseStatus, payload.nextEpisodeDate)
    account = optional_account(request)
    with get_connection(request.app.state.settings) as conn:
        studio = conn.execute("SELECT id FROM anime.studios WHERE id = %s", (payload.studioId,)).fetchone()
        if studio is None:
            raise ApiError(404, "STUDIO_NOT_FOUND", "Студия анимации с указанным идентификатором не найдена")
        genres = _validate_genres(conn, payload.genres)
        row = conn.execute(
            """
            INSERT INTO anime.anime (
                studio_id, original_title, localized_title, poster_url, anime_type,
                release_year, season, director, episodes_count, release_status,
                next_episode_date, age_rating
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING id
            """,
            (
                payload.studioId,
                payload.originalTitle,
                payload.localizedTitle,
                payload.posterUrl,
                payload.animeType,
                payload.releaseYear,
                payload.season,
                payload.director,
                payload.episodesCount,
                payload.releaseStatus,
                payload.nextEpisodeDate,
                payload.ageRating,
            ),
        ).fetchone()
        with conn.cursor() as cursor:
            cursor.executemany(
                "INSERT INTO anime.anime_genres (anime_id, genre_code) VALUES (%s, %s)",
                [(row["id"], code) for code in genres],
            )
        data = _detail_payload(conn, row["id"], account)
    return {"data": data}


@router.patch(
    "/{anime_id}",
    response_model=AnimeEnvelope,
    summary="Редактирование аниме и статуса выхода",
    description=(
        "Доступно Оператору и Администратору. Передаются только изменяемые поля. "
        "Статус ONGOING требует дату следующей серии, COMPLETED — null."
    ),
    responses={
        400: {"model": ErrorEnvelope, "description": "VALIDATION_ERROR, INVALID_GENRE_CODE"},
        404: {"model": ErrorEnvelope, "description": "ANIME_NOT_FOUND, STUDIO_NOT_FOUND"},
        422: {"model": ErrorEnvelope, "description": "NEXT_EPISODE_DATE_INVALID"},
    },
    dependencies=[Depends(require_user_header)],
)
@allow_roles("OPERATOR", "ADMIN")
def update_anime(anime_id: UUID, payload: AnimeUpdateRequest, request: Request) -> dict:
    fields = payload.model_fields_set
    if not fields:
        raise validation_error("Нужно передать хотя бы одно изменяемое поле")
    non_nullable = {
        "studioId", "originalTitle", "localizedTitle", "genres", "animeType",
        "releaseYear", "season", "director", "episodesCount", "releaseStatus", "ageRating",
    }
    for name in non_nullable & fields:
        if getattr(payload, name) is None:
            raise validation_error("Поле не может быть null", **{name: "Ожидается значение"})

    column_map = {
        "studioId": "studio_id",
        "originalTitle": "original_title",
        "localizedTitle": "localized_title",
        "posterUrl": "poster_url",
        "animeType": "anime_type",
        "releaseYear": "release_year",
        "season": "season",
        "director": "director",
        "episodesCount": "episodes_count",
        "releaseStatus": "release_status",
        "nextEpisodeDate": "next_episode_date",
        "ageRating": "age_rating",
    }

    with get_connection(request.app.state.settings) as conn:
        current = conn.execute("SELECT * FROM anime.anime WHERE id = %s", (anime_id,)).fetchone()
        if current is None:
            raise ApiError(404, "ANIME_NOT_FOUND", "Аниме с указанным ID не найдено")

        final_status = payload.releaseStatus if "releaseStatus" in fields else current["release_status"]
        final_date = payload.nextEpisodeDate if "nextEpisodeDate" in fields else current["next_episode_date"]
        _validate_next_episode(final_status, final_date)

        if "studioId" in fields:
            studio = conn.execute(
                "SELECT id FROM anime.studios WHERE id = %s", (payload.studioId,)
            ).fetchone()
            if studio is None:
                raise ApiError(404, "STUDIO_NOT_FOUND", "Студия анимации с указанным идентификатором не найдена")

        new_genres: list[str] | None = None
        if "genres" in fields:
            new_genres = _validate_genres(conn, payload.genres or [])

        assignments: list[str] = []
        params: list[Any] = []
        for field_name, column in column_map.items():
            if field_name in fields:
                assignments.append(f"{column} = %s")
                params.append(getattr(payload, field_name))
        if assignments:
            params.append(anime_id)
            conn.execute(f"UPDATE anime.anime SET {', '.join(assignments)} WHERE id = %s", params)
        if new_genres is not None:
            conn.execute("DELETE FROM anime.anime_genres WHERE anime_id = %s", (anime_id,))
            with conn.cursor() as cursor:
                cursor.executemany(
                    "INSERT INTO anime.anime_genres (anime_id, genre_code) VALUES (%s, %s)",
                    [(anime_id, code) for code in new_genres],
                )
        data = _detail_payload(conn, anime_id, optional_account(request))
    return {"data": data}


@router.delete(
    "/{anime_id}",
    response_model=Envelope[DeletedData],
    summary="Удаление аниме",
    description="Доступно только Администратору. Оценки и комментарии удаляются каскадно.",
    responses={404: {"model": ErrorEnvelope, "description": "ANIME_NOT_FOUND"}},
    dependencies=[Depends(require_user_header)],
)
@allow_roles("ADMIN")
def delete_anime(anime_id: UUID, request: Request) -> dict:
    with get_connection(request.app.state.settings) as conn:
        row = conn.execute(
            "DELETE FROM anime.anime WHERE id = %s RETURNING id", (anime_id,)
        ).fetchone()
    if row is None:
        raise ApiError(404, "ANIME_NOT_FOUND", "Аниме с указанным ID не найдено")
    return {"data": {"id": anime_id, "deleted": True}}
