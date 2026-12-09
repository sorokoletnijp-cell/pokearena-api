'use strict';

const express = require('express');
const typeMaskRouter = require('./routes/typeMask');

const app = express();

app.use(express.json({ limit: '16kb' }));
app.use('/api/v1', typeMaskRouter);

// Ошибки разбора JSON и прочие непойманные исключения — в едином формате.
app.use((err, req, res, next) => {          // eslint-disable-line no-unused-vars
  if (err.type === 'entity.parse.failed') {
    return res.status(400).json({
      error: {
        code: 'VALIDATION_ERROR',
        message: 'Тело запроса не является корректным JSON',
        details: [],
      },
    });
  }

  console.error(err);
  return res.status(500).json({
    error: {
      code: 'INTERNAL_ERROR',
      message: 'Внутренняя ошибка сервера',
      details: [],
    },
  });
});

module.exports = app;
