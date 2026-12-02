"""Sprint 10 (P0 from the Product Owner): the "Konta demonstracyjne" panel of the login page — ONLY in an isolated demo.

The accounts come from the CURRENT demo session, never from code or old log files:
- when the server starts, every listed password is checked against the account database; an account whose password
  does not authenticate (or that is inactive) is not listed at all;
- every time the login page is shown, the stored password hash must still be the one checked at start; an account whose
  password was changed during the demonstration is listed without a password.

The panel only fills the form. Logging in goes through the normal form, CSRF check, throttle and authentication; nothing
here creates a session. A configuration with demo accounts outside a demo is refused (`create_app`).
"""
from __future__ import annotations

from pathlib import Path

from . import auth


def verified(auth_db: Path, accounts: dict[str, str]) -> list[dict]:
    """Accounts whose password authenticates now, in the given order, with their real display name and roles."""
    conn = auth.connect(auth_db)
    try:
        out = []
        for username, password in accounts.items():
            row = conn.execute('SELECT id, display_name, system_role, password_hash, active FROM users WHERE username = ?', (username,)).fetchone()
            if row is None or not row[4] or not auth.verify_password(password, row[3]):
                continue  # it would not log in: never shown
            roles = sorted({role for (role,) in conn.execute('SELECT role FROM user_projects WHERE user_id = ?', (row[0],))})
            out.append({'username': username, 'password': password, 'display_name': row[1], 'system_role': row[2], 'roles': roles,
                        'hash': row[3]})
        return out
    finally:
        conn.close()


def current(conn, panel: list[dict]) -> list[dict]:
    """The panel for one page view: a password only while the account still has the hash verified at start."""
    if not panel:
        return []
    names = [a['username'] for a in panel]
    stored = dict(conn.execute(f"SELECT username, password_hash FROM users WHERE active = 1 AND username IN ({','.join('?' * len(names))})",
                               names).fetchall())
    out = []
    for a in panel:
        if a['username'] not in stored:
            continue  # deactivated meanwhile
        same = stored[a['username']] == a['hash']
        out.append({**{k: v for k, v in a.items() if k not in ('hash', 'password')}, 'password': a['password'] if same else None})
    return out
