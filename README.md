# PokéArena API — вариант 19

> Лабораторные работы №4 и №5 по теме «Сервис рекомендаций аниме» находятся в каталоге
> [`anime_recommendations/`](anime_recommendations/). Отчёты по ЛР4 и ЛР5 — в папке `docs`
> внутри этого каталога.

Лабораторная работа №3 по дисциплине «Технологии разработки программного обеспечения».
Проект продолжает ТЗ и схему БД из лабораторных работ №1 и №2.

Endpoint принимает строку из нулей и единиц, инвертирует её (0 → 1, 1 → 0)
и возвращает инвертированную строку вместе с её десятичным значением.
В PokéArena строка трактуется как маска покрытия стихий: единица в позиции `i`
означает, что команда бьёт стихию `i` вдвое сильнее; инверсия даёт стихии,
которые команда не покрывает.

## Стек

- Node.js 18+ (проверено на 26.14.0) + Express 4
- PostgreSQL 16+ (проверено на 19.0)
- Git Bash, Visual Studio Code

## Структура

```
pokearena-api/
├─ package.json
├─ .env.example
├─ README.md
├─ sql/
│  └─ 001_init.sql
└─ src/
   ├─ app.js
   ├─ server.js
   ├─ db.js
   └─ routes/
      └─ typeMask.js
```

## Запуск на другом компьютере

Нужны Git for Windows, Node.js LTS и PostgreSQL (при установке запомните пароль
пользователя `postgres`).

```bash
git clone https://github.com/sorokoletnijp-cell/pokearena-api.git
cd pokearena-api

# В Git Bash утилиты PostgreSQL обычно не в PATH — добавьте папку bin своей версии:
export PATH="/c/Program Files/PostgreSQL/19/bin:$PATH"

createdb -U postgres -h localhost pokearena
psql -U postgres -h localhost -d pokearena -f sql/001_init.sql

cp .env.example .env
# В .env укажите свой пароль:
# DATABASE_URL=postgresql://postgres:ВАШ_ПАРОЛЬ@localhost:5432/pokearena

npm install
npm start                 # PokéArena API слушает http://localhost:3000
```

Сервер занимает окно терминала; запросы отправляйте из второго окна Git Bash.

## Запрос

`POST /api/v1/type-mask/invert`

Заголовки: `Content-Type: application/json`, `X-User-Id: <uuid вошедшей учётной записи>`.

Тело: `{"mask": "<1–18 символов, только 0 и 1>"}`.

```bash
curl -s -X POST http://localhost:3000/api/v1/type-mask/invert \
  -H "Content-Type: application/json" \
  -H "X-User-Id: 11111111-1111-4111-8111-111111111101" \
  -d '{"mask":"10110"}'
```

```json
{
  "data": {
    "sourceMask": "10110",
    "invertedMask": "01001",
    "sourceDecimal": 22,
    "decimal": 9,
    "bits": 5
  }
}
```

## Примеры

| mask | invertedMask | sourceDecimal | decimal |
|---|---|---|---|
| `10110` | `01001` | 22 | 9 |
| `0000` | `1111` | 0 | 15 |
| `1111` | `0000` | 15 | 0 |
| `111111111111111111` | `000000000000000000` | 262143 | 0 |

## Ошибки

Единый формат:

```json
{
  "error": {
    "code": "VALIDATION_ERROR",
    "message": "Поле mask содержит символы, отличные от 0 и 1",
    "details": [
      { "field": "mask", "message": "Допустимы только 0 и 1" }
    ]
  }
}
```

| HTTP | Код | Когда возникает |
|---|---|---|
| 400 | `VALIDATION_ERROR` | Тело не JSON, `mask` отсутствует или не строка, пустая строка, длина больше 18, символы кроме 0 и 1, `X-User-Id` не UUID |
| 401 | `UNAUTHORIZED` | Нет заголовка `X-User-Id` или вход не выполнен |
| 403 | `ACCOUNT_BLOCKED` | Учётная запись заблокирована |
| 404 | `ACCOUNT_NOT_FOUND` | Учётной записи с таким id нет |
| 500 | `INTERNAL_ERROR` | Ошибка доступа к базе данных |

Неуспешные запросы не пишутся в журнал `mask_conversions`.

## Проверка

Позитивные и негативные сценарии из отчёта (раздел 5) проверяются запросами `curl`,
например:

```bash
# пустая строка
curl -s -X POST http://localhost:3000/api/v1/type-mask/invert \
  -H "Content-Type: application/json" \
  -H "X-User-Id: 11111111-1111-4111-8111-111111111101" \
  -d '{"mask":""}'
```

Проверить журнал в базе:

```bash
export PATH="/c/Program Files/PostgreSQL/19/bin:$PATH"
psql -U postgres -h localhost -d pokearena \
  -c "SELECT source_mask, inverted_mask, decimal_value FROM mask_conversions;"
```
