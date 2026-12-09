'use strict';

const express = require('express');
const { pool } = require('../db');

const router = express.Router();

// В PokéArena 18 стихий: маска покрытия команды — это 18 бит.
const MAX_BITS = 18;
const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;

function fail(res, status, code, message, details = []) {
  return res.status(status).json({ error: { code, message, details } });
}

/**
 * POST /api/v1/type-mask/invert
 * Вариант 19: принимает строку из нулей и единиц, инвертирует её
 * (0 -> 1, 1 -> 0) и возвращает инвертированную строку вместе
 * с её десятичным значением.
 */
router.post('/type-mask/invert', async (req, res) => {
  // 1. Аутентификация по заголовку X-User-Id (как во всём API PokéArena).
  const userId = req.get('X-User-Id');
  if (!userId) {
    return fail(res, 401, 'UNAUTHORIZED', 'Не передан заголовок X-User-Id');
  }
  if (!UUID_RE.test(userId)) {
    return fail(res, 400, 'VALIDATION_ERROR', 'X-User-Id не является UUID',
      [{ field: 'X-User-Id', message: 'Ожидается UUID версии 1-5' }]);
  }

  // 2. Валидация входной строки.
  const mask = req.body ? req.body.mask : undefined;
  if (typeof mask !== 'string') {
    return fail(res, 400, 'VALIDATION_ERROR', 'Поле mask должно быть строкой',
      [{ field: 'mask', message: 'Ожидается строка из нулей и единиц' }]);
  }

  const bits = mask.trim();
  if (bits.length === 0) {
    return fail(res, 400, 'VALIDATION_ERROR', 'Поле mask пустое',
      [{ field: 'mask', message: 'Строка не может быть пустой' }]);
  }
  if (bits.length > MAX_BITS) {
    return fail(res, 400, 'VALIDATION_ERROR', `Длина mask больше ${MAX_BITS} бит`,
      [{ field: 'mask', message: `Не больше ${MAX_BITS} символов` }]);
  }
  if (!/^[01]+$/.test(bits)) {
    return fail(res, 400, 'VALIDATION_ERROR',
      'Поле mask содержит символы, отличные от 0 и 1',
      [{ field: 'mask', message: 'Допустимы только 0 и 1' }]);
  }

  // 3. Инверсия: каждый 0 заменяется на 1, каждая 1 — на 0.
  const inverted = bits.replace(/[01]/g, (bit) => (bit === '0' ? '1' : '0'));
  const sourceDecimal = parseInt(bits, 2);
  const decimal = parseInt(inverted, 2);

  // 4. Проверка учётной записи и запись в журнал.
  try {
    const { rows } = await pool.query(
      'SELECT id, is_logged_in, is_blocked FROM accounts WHERE id = $1',
      [userId],
    );

    if (rows.length === 0) {
      return fail(res, 404, 'ACCOUNT_NOT_FOUND', 'Учётной записи с таким id нет');
    }
    if (rows[0].is_blocked) {
      return fail(res, 403, 'ACCOUNT_BLOCKED', 'Учётная запись заблокирована');
    }
    if (!rows[0].is_logged_in) {
      return fail(res, 401, 'UNAUTHORIZED', 'Вход в учётную запись не выполнен');
    }

    await pool.query(
      `INSERT INTO mask_conversions
         (account_id, source_mask, inverted_mask, decimal_value)
       VALUES ($1, $2, $3, $4)`,
      [userId, bits, inverted, decimal],
    );
  } catch (err) {
    console.error('type-mask/invert:', err.message);
    return fail(res, 500, 'INTERNAL_ERROR', 'Ошибка доступа к базе данных');
  }

  // 5. Ответ клиенту.
  return res.status(200).json({
    data: {
      sourceMask: bits,
      invertedMask: inverted,
      sourceDecimal,
      decimal,
      bits: bits.length,
    },
  });
});

module.exports = router;
