"""SQLite storage for user-owned research sessions."""

import sqlite3
from contextlib import closing, contextmanager
from hashlib import sha256
from os import getenv
from pathlib import Path
from uuid import uuid4


HISTORY_LIMIT = 10


class SessionNotFound(Exception):
    pass


class SessionChanged(Exception):
    pass


class SessionStore:
    def __init__(self, path: Path):
        self.path = path

    @classmethod
    def from_env(cls):
        return cls(Path(getenv("RESEARCH_DB_PATH", ".research-data/sessions.sqlite3")))

    @contextmanager
    def _connect(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path)) as db:
            db.execute("PRAGMA foreign_keys = ON")
            db.execute("""
                CREATE TABLE IF NOT EXISTS users (
                    id TEXT PRIMARY KEY,
                    token_hash TEXT NOT NULL UNIQUE
                )
            """)
            db.execute("""
                CREATE TABLE IF NOT EXISTS sessions (
                    id TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL,
                    revision INTEGER NOT NULL DEFAULT 0
                )
            """)
            db.execute("""
                CREATE TABLE IF NOT EXISTS turns (
                    session_id TEXT NOT NULL REFERENCES sessions(id),
                    number INTEGER NOT NULL,
                    question TEXT NOT NULL,
                    answer TEXT NOT NULL,
                    PRIMARY KEY (session_id, number)
                )
            """)
            with db:
                yield db

    def set_user_token(self, user_id: str, token: str) -> None:
        with self._connect() as db:
            db.execute(
                """INSERT INTO users (id, token_hash) VALUES (?, ?)
                   ON CONFLICT(id) DO UPDATE SET token_hash = excluded.token_hash""",
                (user_id, sha256(token.encode()).hexdigest()),
            )

    def user_for_token(self, token: str) -> str | None:
        with self._connect() as db:
            user = db.execute(
                "SELECT id FROM users WHERE token_hash = ?",
                (sha256(token.encode()).hexdigest(),),
            ).fetchone()
            return user[0] if user else None

    def list_sessions(self, user_id: str) -> list[str]:
        with self._connect() as db:
            return [
                row[0] for row in db.execute(
                    "SELECT id FROM sessions WHERE user_id = ? ORDER BY rowid DESC",
                    (user_id,),
                )
            ]

    def load(self, user_id: str, session_id: str) -> tuple[int, tuple[tuple[str, str], ...]]:
        with self._connect() as db:
            db.execute("BEGIN")
            session = db.execute(
                "SELECT revision FROM sessions WHERE id = ? AND user_id = ?",
                (session_id, user_id),
            ).fetchone()
            if session is None:
                raise SessionNotFound
            turns = db.execute(
                """SELECT question, answer FROM turns WHERE session_id = ?
                   ORDER BY number DESC LIMIT ?""",
                (session_id, HISTORY_LIMIT),
            ).fetchall()
            return session[0], tuple(reversed(turns))

    def append(
        self, user_id: str, session_id: str | None, revision: int, question: str, answer: str
    ) -> str:
        with self._connect() as db:
            if session_id is None:
                session_id = str(uuid4())
                db.execute(
                    "INSERT INTO sessions (id, user_id, revision) VALUES (?, ?, 1)",
                    (session_id, user_id),
                )
            else:
                updated = db.execute(
                    """UPDATE sessions SET revision = revision + 1
                       WHERE id = ? AND user_id = ? AND revision = ?""",
                    (session_id, user_id, revision),
                )
                if updated.rowcount != 1:
                    raise SessionChanged
            db.execute(
                "INSERT INTO turns (session_id, number, question, answer) VALUES (?, ?, ?, ?)",
                (session_id, revision + 1, question, answer),
            )
        return session_id
