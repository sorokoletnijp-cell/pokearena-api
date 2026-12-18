-- 02_schema.sql
-- Схема anime: 7 таблиц, индексы, триггеры updated_at и два представления
-- с вычисляемыми рейтингами. Скрипт можно запускать повторно: схема
-- пересоздаётся с нуля, данные в ней при этом удаляются.

BEGIN;

DROP SCHEMA IF EXISTS anime CASCADE;
CREATE SCHEMA anime;
SET LOCAL search_path TO anime, public;

CREATE FUNCTION anime.set_updated_at()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    NEW.updated_at = now();
    RETURN NEW;
END;
$$;

CREATE TABLE anime.accounts (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    email           varchar(320) NOT NULL,
    password_hash   text NOT NULL,
    nickname        varchar(50) NOT NULL,
    full_name       varchar(200) NOT NULL,
    role            varchar(16) NOT NULL,
    email_confirmed boolean NOT NULL DEFAULT false,
    is_logged_in    boolean NOT NULL DEFAULT false,
    created_at      timestamptz NOT NULL DEFAULT now(),
    updated_at      timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT accounts_email_uq UNIQUE (email),
    CONSTRAINT accounts_nickname_uq UNIQUE (nickname),
    CONSTRAINT accounts_email_lower_chk CHECK (email = lower(email)),
    CONSTRAINT accounts_email_len_chk CHECK (char_length(email) BETWEEN 3 AND 320),
    CONSTRAINT accounts_nickname_chk CHECK (nickname ~ '^[A-Za-zА-Яа-яЁё0-9_]{2,50}$'),
    CONSTRAINT accounts_full_name_chk CHECK (char_length(btrim(full_name)) BETWEEN 1 AND 200),
    CONSTRAINT accounts_role_chk CHECK (role IN ('USER', 'OPERATOR', 'ADMIN')),
    CONSTRAINT accounts_password_hash_chk CHECK (char_length(password_hash) >= 20)
);

CREATE TABLE anime.studios (
    id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    name         varchar(150) NOT NULL,
    country      varchar(100) NOT NULL DEFAULT 'Япония',
    founded_year smallint,
    description  text,
    created_at   timestamptz NOT NULL DEFAULT now(),
    updated_at   timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT studios_name_uq UNIQUE (name),
    CONSTRAINT studios_name_chk CHECK (char_length(btrim(name)) BETWEEN 1 AND 150),
    CONSTRAINT studios_country_chk CHECK (char_length(btrim(country)) BETWEEN 1 AND 100),
    CONSTRAINT studios_founded_year_chk CHECK (founded_year IS NULL OR founded_year BETWEEN 1917 AND 2100)
);

CREATE TABLE anime.genres (
    code  varchar(32) PRIMARY KEY,
    title varchar(100) NOT NULL,
    CONSTRAINT genres_title_uq UNIQUE (title),
    CONSTRAINT genres_code_chk CHECK (char_length(btrim(code)) BETWEEN 1 AND 32),
    CONSTRAINT genres_title_chk CHECK (char_length(btrim(title)) BETWEEN 1 AND 100)
);

CREATE TABLE anime.anime (
    id                uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    studio_id         uuid NOT NULL,
    original_title    varchar(250) NOT NULL,
    localized_title   varchar(250) NOT NULL,
    poster_url        varchar(500),
    anime_type        varchar(16) NOT NULL,
    release_year      smallint NOT NULL,
    season            varchar(16) NOT NULL,
    director          varchar(150) NOT NULL,
    episodes_count    integer NOT NULL,
    release_status    varchar(16) NOT NULL,
    next_episode_date date,
    age_rating        varchar(16) NOT NULL,
    created_at        timestamptz NOT NULL DEFAULT now(),
    updated_at        timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT anime_studio_fk FOREIGN KEY (studio_id)
        REFERENCES anime.studios (id) ON DELETE RESTRICT,
    CONSTRAINT anime_original_title_chk CHECK (char_length(btrim(original_title)) BETWEEN 1 AND 250),
    CONSTRAINT anime_localized_title_chk CHECK (char_length(btrim(localized_title)) BETWEEN 1 AND 250),
    CONSTRAINT anime_type_chk CHECK (anime_type IN ('TV', 'MOVIE', 'OVA')),
    CONSTRAINT anime_release_year_chk CHECK (release_year BETWEEN 1960 AND 2100),
    CONSTRAINT anime_season_chk CHECK (season IN ('WINTER', 'SPRING', 'SUMMER', 'FALL')),
    CONSTRAINT anime_director_chk CHECK (char_length(btrim(director)) BETWEEN 1 AND 150),
    CONSTRAINT anime_episodes_chk CHECK (episodes_count >= 1),
    CONSTRAINT anime_status_chk CHECK (release_status IN ('ONGOING', 'COMPLETED')),
    CONSTRAINT anime_age_rating_chk CHECK (age_rating IN ('G', 'PG', 'PG_13', 'R_17', 'R_PLUS')),
    CONSTRAINT anime_next_episode_chk CHECK (
        (release_status = 'ONGOING' AND next_episode_date IS NOT NULL)
        OR (release_status = 'COMPLETED' AND next_episode_date IS NULL)
    )
);

CREATE TABLE anime.anime_genres (
    anime_id   uuid NOT NULL,
    genre_code varchar(32) NOT NULL,
    CONSTRAINT anime_genres_pk PRIMARY KEY (anime_id, genre_code),
    CONSTRAINT anime_genres_anime_fk FOREIGN KEY (anime_id)
        REFERENCES anime.anime (id) ON DELETE CASCADE,
    CONSTRAINT anime_genres_genre_fk FOREIGN KEY (genre_code)
        REFERENCES anime.genres (code) ON DELETE RESTRICT
);

CREATE TABLE anime.ratings (
    id         uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    anime_id   uuid NOT NULL,
    account_id uuid NOT NULL,
    value      smallint NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT ratings_anime_fk FOREIGN KEY (anime_id)
        REFERENCES anime.anime (id) ON DELETE CASCADE,
    CONSTRAINT ratings_account_fk FOREIGN KEY (account_id)
        REFERENCES anime.accounts (id) ON DELETE CASCADE,
    CONSTRAINT ratings_anime_account_uq UNIQUE (anime_id, account_id),
    CONSTRAINT ratings_value_chk CHECK (value BETWEEN 1 AND 10)
);

CREATE TABLE anime.comments (
    id         uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    anime_id   uuid NOT NULL,
    account_id uuid NOT NULL,
    body       text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT comments_anime_fk FOREIGN KEY (anime_id)
        REFERENCES anime.anime (id) ON DELETE CASCADE,
    CONSTRAINT comments_account_fk FOREIGN KEY (account_id)
        REFERENCES anime.accounts (id) ON DELETE CASCADE,
    CONSTRAINT comments_body_chk CHECK (char_length(btrim(body)) BETWEEN 1 AND 2000)
);

CREATE INDEX accounts_role_idx ON anime.accounts (role);
CREATE INDEX anime_studio_idx ON anime.anime (studio_id);
CREATE INDEX anime_release_year_idx ON anime.anime (release_year);
CREATE INDEX anime_genres_genre_idx ON anime.anime_genres (genre_code);
CREATE INDEX ratings_anime_idx ON anime.ratings (anime_id);
CREATE INDEX ratings_account_idx ON anime.ratings (account_id);
CREATE INDEX comments_anime_created_idx ON anime.comments (anime_id, created_at DESC);
CREATE INDEX comments_account_idx ON anime.comments (account_id);

CREATE TRIGGER accounts_set_updated_at
    BEFORE UPDATE ON anime.accounts
    FOR EACH ROW EXECUTE FUNCTION anime.set_updated_at();
CREATE TRIGGER studios_set_updated_at
    BEFORE UPDATE ON anime.studios
    FOR EACH ROW EXECUTE FUNCTION anime.set_updated_at();
CREATE TRIGGER anime_set_updated_at
    BEFORE UPDATE ON anime.anime
    FOR EACH ROW EXECUTE FUNCTION anime.set_updated_at();
CREATE TRIGGER ratings_set_updated_at
    BEFORE UPDATE ON anime.ratings
    FOR EACH ROW EXECUTE FUNCTION anime.set_updated_at();
CREATE TRIGGER comments_set_updated_at
    BEFORE UPDATE ON anime.comments
    FOR EACH ROW EXECUTE FUNCTION anime.set_updated_at();

-- Рейтинг аниме: среднее по его оценкам, округлённое до сотых.
CREATE VIEW anime.v_anime_ratings AS
SELECT r.anime_id,
       ROUND(AVG(r.value)::numeric, 2) AS rating_average,
       COUNT(*)::integer AS rating_count
FROM anime.ratings r
GROUP BY r.anime_id;

-- Рейтинг студии: среднее по всем оценкам всех её аниме.
CREATE VIEW anime.v_studio_ratings AS
SELECT a.studio_id,
       ROUND(AVG(r.value)::numeric, 2) AS rating_average,
       COUNT(*)::integer AS rating_count
FROM anime.ratings r
JOIN anime.anime a ON a.id = r.anime_id
GROUP BY a.studio_id;

COMMIT;

