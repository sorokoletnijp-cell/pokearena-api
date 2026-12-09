-- PokéArena: схема для endpoint-а инверсии битовой маски стихий.
-- Лабораторная работа №3, вариант 19.

CREATE EXTENSION IF NOT EXISTS pgcrypto;

CREATE TABLE IF NOT EXISTS accounts (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    email           varchar(320) NOT NULL UNIQUE,
    password_hash   text         NOT NULL,
    display_name    varchar(100) NOT NULL,
    role            varchar(16)  NOT NULL DEFAULT 'USER',
    email_confirmed boolean      NOT NULL DEFAULT false,
    is_logged_in    boolean      NOT NULL DEFAULT false,
    is_blocked      boolean      NOT NULL DEFAULT false,
    region          varchar(100) NULL,
    created_at      timestamptz  NOT NULL DEFAULT now(),
    updated_at      timestamptz  NOT NULL DEFAULT now()
);

-- Журнал преобразований: одна строка на каждый успешный вызов endpoint-а.
CREATE TABLE IF NOT EXISTS mask_conversions (
    id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    account_id     uuid NOT NULL REFERENCES accounts (id) ON DELETE CASCADE,
    source_mask    varchar(18) NOT NULL,
    inverted_mask  varchar(18) NOT NULL,
    decimal_value  integer     NOT NULL,
    created_at     timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT mask_conversions_source_chk
        CHECK (source_mask ~ '^[01]{1,18}$'),
    CONSTRAINT mask_conversions_inverted_chk
        CHECK (inverted_mask ~ '^[01]{1,18}$')
);

CREATE INDEX IF NOT EXISTS mask_conversions_account_idx
    ON mask_conversions (account_id, created_at DESC);

-- Учебная учётная запись для проверки запросов.
INSERT INTO accounts (id, email, password_hash, display_name, role,
                      email_confirmed, is_logged_in)
VALUES ('11111111-1111-4111-8111-111111111101', 'ivanov@poke.example',
        'demo-hash', 'Иван Иванов', 'USER', true, true)
ON CONFLICT (id) DO NOTHING;
