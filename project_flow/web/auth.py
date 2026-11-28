"""Local identities for the web application: scrypt password hashes, server-side sessions, CSRF tokens.

Separate SQLite file from business data. No default passwords: every account is created explicitly.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

from ..workflow import ROLES

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
  id INTEGER PRIMARY KEY,
  username TEXT NOT NULL UNIQUE CHECK (length(username) BETWEEN 2 AND 40),
  display_name TEXT NOT NULL,
  password_hash TEXT NOT NULL CHECK (password_hash LIKE 'scrypt$%'),
  system_role TEXT NOT NULL CHECK (system_role IN ('USER', 'ADMIN')),
  active INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1))
) STRICT;
CREATE TABLE IF NOT EXISTS user_projects (
  user_id INTEGER NOT NULL REFERENCES users(id),
  project_id TEXT NOT NULL,
  role TEXT NOT NULL,
  PRIMARY KEY (user_id, project_id)
) STRICT;
CREATE TABLE IF NOT EXISTS sessions (
  token_hash TEXT PRIMARY KEY,
  user_id INTEGER NOT NULL REFERENCES users(id),
  csrf TEXT NOT NULL,
  created_at TEXT NOT NULL,
  expires_at TEXT NOT NULL
) STRICT;
"""
SCRYPT_N, SCRYPT_R, SCRYPT_P = 2 ** 14, 8, 1
MIN_PASSWORD = 10
_DUMMY = None


def connect(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, isolation_level=None, timeout=5)
    conn.execute('PRAGMA foreign_keys = ON')
    conn.executescript(SCHEMA)
    return conn


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode().rstrip('=')


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + '=' * (-len(text) % 4))


def hash_password(password: str) -> str:
    if len(password) < MIN_PASSWORD:
        raise ValueError(f'password must have at least {MIN_PASSWORD} characters')
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=SCRYPT_N, r=SCRYPT_R, p=SCRYPT_P, dklen=32)
    return f'scrypt${SCRYPT_N}${SCRYPT_R}${SCRYPT_P}${_b64(salt)}${_b64(digest)}'


def verify_password(password: str, stored: str) -> bool:
    try:
        _, n, r, p, salt, digest = stored.split('$')
        actual = hashlib.scrypt(password.encode(), salt=_unb64(salt), n=int(n), r=int(r), p=int(p), dklen=32)
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(actual, _unb64(digest))


def create_user(conn: sqlite3.Connection, username: str, display_name: str, password: str,
                system_role: str = 'USER', projects: dict[str, str] | None = None) -> int:
    if any(role not in ROLES for role in (projects or {}).values()):
        raise ValueError('unknown project role')
    with conn:
        conn.execute('BEGIN IMMEDIATE')
        user_id = conn.execute('INSERT INTO users (username, display_name, password_hash, system_role) VALUES (?, ?, ?, ?)',
                               (username, display_name, hash_password(password), system_role)).lastrowid
        conn.executemany('INSERT INTO user_projects VALUES (?, ?, ?)',
                         [(user_id, pid, role) for pid, role in sorted((projects or {}).items())])
    return user_id


def authenticate(conn: sqlite3.Connection, username: str, password: str) -> int | None:
    global _DUMMY
    row = conn.execute('SELECT id, password_hash FROM users WHERE username = ? AND active = 1', (username,)).fetchone()
    if row is None:
        _DUMMY = _DUMMY or hash_password(secrets.token_urlsafe(16))
        verify_password(password, _DUMMY)  # similar timing for unknown users
        return None
    return row[0] if verify_password(password, row[1]) else None


def _stamp(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def new_session(conn: sqlite3.Connection, user_id: int, now: datetime, hours: int) -> str:
    token = secrets.token_urlsafe(32)
    conn.execute('DELETE FROM sessions WHERE expires_at <= ?', (_stamp(now),))
    conn.execute('INSERT INTO sessions VALUES (?, ?, ?, ?, ?)', (_token_hash(token), user_id, secrets.token_urlsafe(32),
                                                                 _stamp(now), _stamp(now + timedelta(hours=hours))))
    return token


def session_user(conn: sqlite3.Connection, token: str | None, now: datetime) -> dict | None:
    if not token or len(token) > 100:
        return None
    row = conn.execute('SELECT u.id, u.username, u.display_name, u.system_role, s.csrf FROM sessions s '
                       'JOIN users u ON u.id = s.user_id WHERE s.token_hash = ? AND s.expires_at > ? AND u.active = 1',
                       (_token_hash(token), _stamp(now))).fetchone()
    if row is None:
        return None
    projects = dict(conn.execute('SELECT project_id, role FROM user_projects WHERE user_id = ? ORDER BY project_id', (row[0],)))
    return {'id': row[0], 'username': row[1], 'display_name': row[2], 'system_role': row[3], 'csrf': row[4],
            'projects': projects}


def end_session(conn: sqlite3.Connection, token: str | None) -> None:
    if token:
        conn.execute('DELETE FROM sessions WHERE token_hash = ?', (_token_hash(token),))


def same(a: str | None, b: str | None) -> bool:
    return bool(a) and bool(b) and hmac.compare_digest(a.encode(), b.encode())


class LoginThrottle:
    """Failed-login limiter with bounded memory: entries expire after `window` seconds and at most `max_keys`
    usernames are tracked (oldest evicted first)."""

    def __init__(self, max_keys: int = 1000, window: float = 300.0, limit: int = 5, clock=None):
        import time
        self.max_keys, self.window, self.limit = max_keys, window, limit
        self.clock = clock or time.monotonic
        self._failures: dict[str, list[float]] = {}

    def _prune(self) -> float:
        now = self.clock()
        for key in [k for k, stamps in self._failures.items() if now - stamps[-1] >= self.window]:
            del self._failures[key]
        return now

    def blocked(self, username: str) -> bool:
        now = self._prune()
        return sum(1 for s in self._failures.get(username, []) if now - s < self.window) >= self.limit

    def fail(self, username: str) -> None:
        now = self._prune()
        stamps = [s for s in self._failures.pop(username, []) if now - s < self.window][-self.limit:]
        self._failures[username] = stamps + [now]  # re-insert: dict order = recency
        while len(self._failures) > self.max_keys:
            del self._failures[next(iter(self._failures))]

    def clear(self, username: str) -> None:
        self._failures.pop(username, None)

    def __len__(self) -> int:
        self._prune()
        return len(self._failures)
