-- 01_create_database.sql
-- Запускать в psql, подключившись к служебной базе postgres:
--   psql -U postgres -d postgres -f db/01_create_database.sql
-- Скрипт идемпотентен: база создаётся, только если её ещё нет.
\set ON_ERROR_STOP on

SELECT 'CREATE DATABASE anime_recommendations '
       'WITH ENCODING ''UTF8'' TEMPLATE template0'
WHERE NOT EXISTS (
    SELECT 1 FROM pg_database WHERE datname = 'anime_recommendations'
)\gexec

