const { DatabaseSync } = require('node:sqlite');
function openDatabase(path) {
  const db = new DatabaseSync(path);
  db.exec(`PRAGMA journal_mode=WAL; PRAGMA foreign_keys=ON;
    CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY, user_json TEXT NOT NULL, expires INTEGER NOT NULL);
    CREATE TABLE IF NOT EXISTS orders(id TEXT PRIMARY KEY, owner TEXT NOT NULL, guide_id TEXT NOT NULL DEFAULT '', status TEXT NOT NULL, body TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS messages(id TEXT PRIMARY KEY, order_id TEXT NOT NULL REFERENCES orders(id), sender TEXT NOT NULL, client_id TEXT NOT NULL, content TEXT NOT NULL, sender_name TEXT NOT NULL, at TEXT NOT NULL, UNIQUE(order_id,sender,client_id));
    CREATE TABLE IF NOT EXISTS items(id TEXT PRIMARY KEY, owner TEXT NOT NULL, kind TEXT NOT NULL, body TEXT NOT NULL);
    CREATE INDEX IF NOT EXISTS messages_order ON messages(order_id);
  `);
  return db;
}
module.exports = { openDatabase };
