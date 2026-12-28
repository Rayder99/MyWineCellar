import sqlite3
import unicodedata

from flask import current_app, g

SCHEMA = """
-- Zufällige ID statt fortlaufender Nummer: Foto-URLs werden lange gecacht und dürfen sich nie wiederholen.
CREATE TABLE IF NOT EXISTS photo (
    id   TEXT PRIMARY KEY,
    data BLOB NOT NULL
);
CREATE TABLE IF NOT EXISTS wine (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    name           TEXT NOT NULL,
    grape          TEXT NOT NULL,
    origin         TEXT NOT NULL,
    purchase_place TEXT NOT NULL,
    price_cents    INTEGER CHECK (price_cents >= 0),
    photo          TEXT,
    vintage        INTEGER,
    rating         INTEGER CHECK (rating BETWEEN 1 AND 5),
    -- Name statt Verweis, damit die Angabe das Löschen eines Kontos übersteht.
    added_by       TEXT NOT NULL,
    added_at       TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS user (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    username      TEXT NOT NULL UNIQUE COLLATE NOCASE,
    password_hash TEXT NOT NULL,
    email         TEXT NOT NULL UNIQUE COLLATE NOCASE,
    created_at    TEXT NOT NULL,
    confirmed_at  TEXT
);
"""


def fold(text):
    """Vergleichsform ohne Groß-/Kleinschreibung und Akzente (SQLite faltet nur ASCII)."""
    decomposed = unicodedata.normalize("NFKD", text.casefold())
    return "".join(c for c in decomposed if not unicodedata.combining(c))


def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(current_app.config["DATABASE"])
        g.db.row_factory = sqlite3.Row
        g.db.create_function("fold", 1, fold, deterministic=True)
    return g.db


def close_db(_error=None):
    connection = g.pop("db", None)
    if connection is not None:
        connection.close()


def init_app(app):
    app.teardown_appcontext(close_db)
    with app.app_context():
        get_db().executescript(SCHEMA)
