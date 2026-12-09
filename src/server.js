'use strict';

const app = require('./app');
const { pool } = require('./db');

const port = Number(process.env.PORT || 3000);

const server = app.listen(port, () => {
  console.log(`PokéArena API слушает http://localhost:${port}`);
});

// Аккуратно закрываем соединения с базой при остановке.
async function shutdown() {
  server.close();
  await pool.end();
  process.exit(0);
}

process.on('SIGINT', shutdown);
process.on('SIGTERM', shutdown);
