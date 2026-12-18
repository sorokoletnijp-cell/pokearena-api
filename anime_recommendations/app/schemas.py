"""Pydantic-модели запросов, ответов и документации API."""

from __future__ import annotations

import re
from datetime import date, datetime
from typing import Annotated, Any, Generic, Literal, TypeVar
from uuid import UUID

from pydantic import AfterValidator, BaseModel, ConfigDict, EmailStr, Field, StringConstraints


T = TypeVar("T")


class Envelope(BaseModel, Generic[T]):
    """Успешный ответ API: все данные находятся в поле data."""

    data: T


class ErrorDetail(BaseModel):
    field: str | None = Field(default=None, description="Поле или параметр, в котором найдена ошибка")
    message: str = Field(description="Причина ошибки")


class ErrorBody(BaseModel):
    code: str = Field(description="Машиночитаемый код ошибки")
    message: str = Field(description="Человекочитаемое сообщение")
    details: list[ErrorDetail] = Field(default_factory=list, description="Подробности по полям")


class ErrorEnvelope(BaseModel):
    error: ErrorBody


def _check_password(value: str) -> str:
    if not re.search(r"[A-Za-zА-Яа-яЁё]", value):
        raise ValueError("Пароль должен содержать хотя бы одну букву")
    if not re.search(r"\d", value):
        raise ValueError("Пароль должен содержать хотя бы одну цифру")
    return value


StrongPassword = Annotated[
    str,
    StringConstraints(min_length=8, max_length=128),
    AfterValidator(_check_password),
]
LoginPassword = Annotated[str, StringConstraints(min_length=1, max_length=128)]
Nickname = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        min_length=2,
        max_length=50,
        pattern=r"^[A-Za-zА-Яа-яЁё0-9_]+$",
    ),
]
FullName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
EmailAddress = Annotated[EmailStr, Field(max_length=320)]
Title250 = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=250)]
Director150 = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=150)]
StudioName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=150)]
Country100 = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
GenreCode = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=32)]
CommentBody = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
PosterUrl = Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)]
Description = Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)]

AnimeType = Literal["TV", "MOVIE", "OVA"]
Season = Literal["WINTER", "SPRING", "SUMMER", "FALL"]
ReleaseStatus = Literal["ONGOING", "COMPLETED"]
AgeRating = Literal["G", "PG", "PG_13", "R_17", "R_PLUS"]
Role = Literal["USER", "OPERATOR", "ADMIN"]


# --------------------------------------------------------------------------- #
# Учётные записи и авторизация
# --------------------------------------------------------------------------- #


class RegisterRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: EmailAddress = Field(description="Email, до 320 символов")
    password: StrongPassword = Field(description="От 8 до 128 символов, хотя бы одна буква и одна цифра")
    nickname: Nickname = Field(description="Уникальный никнейм, 2–50 символов")
    fullName: FullName = Field(description="ФИО, до 200 символов")


class RegisterData(BaseModel):
    accountId: UUID
    email: str
    nickname: str


class ConfirmEmailRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: EmailAddress


class ConfirmEmailData(BaseModel):
    emailConfirmed: bool


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=320)]
    password: LoginPassword


class LoginData(BaseModel):
    id: UUID
    email: str
    nickname: str
    fullName: str
    role: Role


class PasswordResetRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: EmailAddress
    newPassword: StrongPassword


class PasswordResetData(BaseModel):
    passwordChanged: bool


class LogoutData(BaseModel):
    loggedOut: bool


class ProfileData(BaseModel):
    id: UUID
    email: str
    nickname: str
    fullName: str
    role: Role
    emailConfirmed: bool


class AccountUpdateRequest(BaseModel):
    """PATCH своего профиля. Лишние поля проверяются в обработчике:
    role/email/password дают UNSUPPORTED_FIELD, остальные — VALIDATION_ERROR."""

    model_config = ConfigDict(extra="allow")

    nickname: Nickname | None = Field(default=None, description="Новый никнейм")
    fullName: FullName | None = Field(default=None, description="Новое ФИО")


class AccountData(BaseModel):
    id: UUID
    email: str
    nickname: str
    fullName: str
    role: Role
    emailConfirmed: bool
    createdAt: datetime


class CreateOperatorRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: EmailAddress
    password: StrongPassword
    nickname: Nickname
    fullName: FullName


class DeletedData(BaseModel):
    id: UUID
    deleted: bool


# --------------------------------------------------------------------------- #
# Справочники и каталог
# --------------------------------------------------------------------------- #


class GenreItem(BaseModel):
    code: str
    title: str


class DictionariesData(BaseModel):
    genres: list[GenreItem]
    types: list[AnimeType]
    seasons: list[Season]
    releaseStatuses: list[ReleaseStatus]
    ageRatings: list[AgeRating]


class HealthData(BaseModel):
    status: Literal["ok"]
    database: str
    postgresVersion: str
    accounts: int
    anime: int
    studios: int
    ratings: int
    comments: int


class AnimeCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    studioId: UUID
    originalTitle: Title250
    localizedTitle: Title250
    posterUrl: PosterUrl | None = None
    genres: list[GenreCode] = Field(min_length=1, description="Коды жанров, минимум один")
    animeType: AnimeType
    releaseYear: int = Field(ge=1960, le=2100)
    season: Season
    director: Director150
    episodesCount: int = Field(ge=1)
    releaseStatus: ReleaseStatus
    nextEpisodeDate: date | None = None
    ageRating: AgeRating


class AnimeUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    studioId: UUID | None = None
    originalTitle: Title250 | None = None
    localizedTitle: Title250 | None = None
    posterUrl: PosterUrl | None = None
    genres: list[GenreCode] | None = Field(default=None, min_length=1)
    animeType: AnimeType | None = None
    releaseYear: int | None = Field(default=None, ge=1960, le=2100)
    season: Season | None = None
    director: Director150 | None = None
    episodesCount: int | None = Field(default=None, ge=1)
    releaseStatus: ReleaseStatus | None = None
    nextEpisodeDate: date | None = None
    ageRating: AgeRating | None = None


class AnimeListData(BaseModel):
    id: UUID
    originalTitle: str
    localizedTitle: str
    posterUrl: str | None
    studioId: UUID
    genres: list[str]
    animeType: AnimeType
    releaseYear: int
    season: Season
    director: str
    episodesCount: int
    releaseStatus: ReleaseStatus
    nextEpisodeDate: date | None
    ageRating: AgeRating
    ratingAverage: float | None
    ratingCount: int


class AnimeDetailData(AnimeListData):
    myRating: int | None
    commentsCount: int


# --------------------------------------------------------------------------- #
# Студии
# --------------------------------------------------------------------------- #


class StudioCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: StudioName
    country: Country100 = Field(default="Япония")
    foundedYear: int | None = Field(default=None, ge=1917, le=2100)
    description: Description | None = None


class StudioUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: StudioName | None = None
    country: Country100 | None = None
    foundedYear: int | None = Field(default=None, ge=1917, le=2100)
    description: Description | None = None


class StudioListItem(BaseModel):
    id: UUID
    name: str
    country: str
    foundedYear: int | None
    description: str | None
    animeCount: int
    ratingAverage: float | None
    ratingCount: int


class StudioCard(StudioListItem):
    animeIds: list[UUID]


# --------------------------------------------------------------------------- #
# Оценки и комментарии
# --------------------------------------------------------------------------- #


class RatingPutRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    value: int = Field(strict=True, ge=1, le=10, description="Целая оценка от 1 до 10")


class RatingPutData(BaseModel):
    animeId: UUID
    value: int
    ratingAverage: float | None
    ratingCount: int
    studioRatingAverage: float | None
    studioRatingCount: int


class RatingDeleteData(BaseModel):
    animeId: UUID
    deleted: bool
    ratingAverage: float | None
    ratingCount: int
    studioRatingAverage: float | None
    studioRatingCount: int


class CommentCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    body: CommentBody


class CommentUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    body: CommentBody


class CommentData(BaseModel):
    id: UUID
    animeId: UUID
    accountId: UUID
    nickname: str
    body: str
    createdAt: datetime
    updatedAt: datetime
    isOwn: bool


class CommentDeleteData(BaseModel):
    id: UUID
    deleted: bool


# --------------------------------------------------------------------------- #
# Итоговые типы-обёртки, используемые в response_model
# --------------------------------------------------------------------------- #


RegisterEnvelope = Envelope[RegisterData]
ConfirmEmailEnvelope = Envelope[ConfirmEmailData]
LoginEnvelope = Envelope[LoginData]
PasswordResetEnvelope = Envelope[PasswordResetData]
LogoutEnvelope = Envelope[LogoutData]
ProfileEnvelope = Envelope[ProfileData]
AccountEnvelope = Envelope[AccountData]
AccountListEnvelope = Envelope[list[AccountData]]
DictionariesEnvelope = Envelope[DictionariesData]
HealthEnvelope = Envelope[HealthData]
AnimeListEnvelope = Envelope[list[AnimeListData]]
AnimeEnvelope = Envelope[AnimeDetailData]
StudioListEnvelope = Envelope[list[StudioListItem]]
StudioEnvelope = Envelope[StudioCard]
RatingEnvelope = Envelope[RatingPutData]
RatingDeleteEnvelope = Envelope[RatingDeleteData]
CommentListEnvelope = Envelope[list[CommentData]]
CommentEnvelope = Envelope[CommentData]


class _ExtraModels(BaseModel):
    """Фиктивные ссылки, чтобы модели ошибок и удаления попали в OpenAPI
    даже там, где они не являются основным response_model."""

    error: ErrorEnvelope | None = None
    deleted: DeletedData | None = None
    commentDelete: CommentDeleteData | None = None
