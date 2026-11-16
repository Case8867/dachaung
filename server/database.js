const { DatabaseSync } = require('node:sqlite');
function openDatabase(path) {
  const db = new DatabaseSync(path);
  db.exec(`PRAGMA journal_mode=WAL; PRAGMA foreign_keys=ON;
    CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY, user_json TEXT NOT NULL, expires INTEGER NOT NULL);
    CREATE TABLE IF NOT EXISTS users(id TEXT PRIMARY KEY, name TEXT NOT NULL, role TEXT NOT NULL, phone_hash TEXT UNIQUE);
    CREATE TABLE IF NOT EXISTS bindings(id TEXT PRIMARY KEY, requester_id TEXT NOT NULL REFERENCES users(id), target_id TEXT NOT NULL REFERENCES users(id), state TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
    CREATE INDEX IF NOT EXISTS bindings_requester ON bindings(requester_id,state);
    CREATE INDEX IF NOT EXISTS bindings_target ON bindings(target_id,state);
    CREATE TABLE IF NOT EXISTS binding_invites(token_hash TEXT PRIMARY KEY, owner_id TEXT NOT NULL REFERENCES users(id), expires INTEGER NOT NULL, used_at INTEGER);
    CREATE TABLE IF NOT EXISTS orders(id TEXT PRIMARY KEY, owner TEXT NOT NULL, guide_id TEXT NOT NULL DEFAULT '', status TEXT NOT NULL, body TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS messages(id TEXT PRIMARY KEY, order_id TEXT NOT NULL REFERENCES orders(id), sender TEXT NOT NULL, client_id TEXT NOT NULL, content TEXT NOT NULL, sender_name TEXT NOT NULL, at TEXT NOT NULL, UNIQUE(order_id,sender,client_id));
    CREATE TABLE IF NOT EXISTS items(id TEXT PRIMARY KEY, owner TEXT NOT NULL, kind TEXT NOT NULL, body TEXT NOT NULL);
    CREATE INDEX IF NOT EXISTS messages_order ON messages(order_id);
  `);
  return db;
}
module.exports = { openDatabase };
