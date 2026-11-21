"""User accounts: credentials + saved profile state.

SQLite, stdlib only (no new dependency) — two tables, `users` (credentials)
and `profiles` (one saved application per user: questionnaire answers, the
generated guidance report, and a record of which documents were last
provided). Document files themselves are never stored here — only a
`document_id -> was it provided` record, so a resumed session can show
prior status without ever persisting the sensitive file content. See
docs/PROJECT_OVERVIEW.md for why this app is otherwise deliberately
stateless/no-DB.
"""
import json
import sqlite3
from contextlib import contextmanager

from werkzeug.security import check_password_hash, generate_password_hash

from .config import DB_PATH

PROFILE_FIELDS = {
    "country": ("country", lambda v: v),
    "target_date": ("target_date", lambda v: v),
    "profile": ("profile_json", json.dumps),
    "latest_guidance": ("latest_guidance_json", json.dumps),
    "last_check": ("last_check_json", json.dumps),
    "provided_doc_ids": ("provided_doc_ids_json", json.dumps),
}

_SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    email         TEXT NOT NULL UNIQUE COLLATE NOCASE,
    password_hash TEXT NOT NULL,
    created_at    TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS profiles (
    user_id               INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    country               TEXT,
    target_date           TEXT,
    profile_json          TEXT NOT NULL DEFAULT '{}',
    latest_guidance_json  TEXT,
    last_check_json       TEXT,
    provided_doc_ids_json TEXT NOT NULL DEFAULT '[]',
    updated_at            TEXT NOT NULL DEFAULT (datetime('now'))
);
"""


class AccountError(Exception):
    """User-facing account problems: duplicate email, bad credentials, etc."""


@contextmanager
def _connect():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db():
    """Create the schema if it doesn't exist yet. Safe to call on every startup."""
    with _connect() as conn:
        conn.executescript(_SCHEMA)


def create_user(email, password):
    """Create a new account (with an empty saved profile) and return its user id."""
    email = (email or "").strip().lower()
    if not email or not password:
        raise AccountError("Email and password are required.")
    password_hash = generate_password_hash(password)
    with _connect() as conn:
        try:
            cur = conn.execute(
                "INSERT INTO users (email, password_hash) VALUES (?, ?)",
                (email, password_hash),
            )
        except sqlite3.IntegrityError:
            raise AccountError("An account with this email already exists.")
        user_id = cur.lastrowid
        conn.execute("INSERT INTO profiles (user_id) VALUES (?)", (user_id,))
    return user_id


def authenticate(email, password):
    """Return the user id if credentials are valid, else raise AccountError."""
    with _connect() as conn:
        row = conn.execute(
            "SELECT id, password_hash FROM users WHERE email = ?",
            ((email or "").strip().lower(),),
        ).fetchone()
    if not row or not check_password_hash(row["password_hash"], password or ""):
        raise AccountError("Invalid email or password.")
    return row["id"]


def get_user_email(user_id):
    with _connect() as conn:
        row = conn.execute("SELECT email FROM users WHERE id = ?", (user_id,)).fetchone()
    return row["email"] if row else None


def get_profile(user_id):
    """Return the saved profile as a plain dict (JSON columns parsed), or None."""
    with _connect() as conn:
        row = conn.execute(
            "SELECT * FROM profiles WHERE user_id = ?", (user_id,)
        ).fetchone()
    if not row:
        return None
    return {
        "country": row["country"],
        "target_date": row["target_date"],
        "profile": json.loads(row["profile_json"]),
        "latest_guidance": json.loads(row["latest_guidance_json"]) if row["latest_guidance_json"] else None,
        "last_check": json.loads(row["last_check_json"]) if row["last_check_json"] else None,
        "provided_doc_ids": json.loads(row["provided_doc_ids_json"]),
    }


def save_profile(user_id, **fields):
    """Upsert a partial update — only the given fields are written; fields
    left out keep whatever was previously saved."""
    unknown = set(fields) - set(PROFILE_FIELDS)
    if unknown:
        raise ValueError(f"Unknown profile field(s): {sorted(unknown)}")

    sets, values = [], []
    for key, value in fields.items():
        column, encode = PROFILE_FIELDS[key]
        sets.append(f"{column} = ?")
        values.append(encode(value))
    sets.append("updated_at = datetime('now')")

    with _connect() as conn:
        conn.execute("INSERT OR IGNORE INTO profiles (user_id) VALUES (?)", (user_id,))
        conn.execute(
            f"UPDATE profiles SET {', '.join(sets)} WHERE user_id = ?",
            (*values, user_id),
        )


def clear_profile(user_id):
    """Reset a user's saved profile back to its empty defaults."""
    with _connect() as conn:
        conn.execute(
            """UPDATE profiles SET country = NULL, target_date = NULL,
               profile_json = '{}', latest_guidance_json = NULL,
               last_check_json = NULL, provided_doc_ids_json = '[]',
               updated_at = datetime('now')
               WHERE user_id = ?""",
            (user_id,),
        )
