"""Sprint 07 / ETAP D: every historical schema version of the data and control databases upgrades to the current one
without losing rows (existing demo and operational databases)."""
import sqlite3

import pytest

from test_web import PASSWORD
from project_flow import store
from project_flow.web import auth


@pytest.mark.parametrize('version', range(1, len(store.MIGRATIONS)))
def test_data_database_upgrades_from_every_version(tmp_path, version):
    path = tmp_path / 'data.sqlite'
    conn = sqlite3.connect(path, isolation_level=None)
    conn.execute('PRAGMA foreign_keys = ON')
    for number, script in enumerate(store.MIGRATIONS[:version], 1):
        conn.executescript(f'BEGIN;\n{script}\nPRAGMA user_version = {number};\nCOMMIT;')
    conn.execute("INSERT INTO projects (project_id) VALUES ('P-OLD')")
    conn.close()
    conn = store.connect(path)
    assert conn.execute('PRAGMA user_version').fetchone()[0] == len(store.MIGRATIONS)
    assert conn.execute('SELECT project_id FROM projects').fetchall() == [('P-OLD',)]
    conn.close()


@pytest.mark.parametrize('version', range(1, len(auth.MIGRATIONS) + 1))
def test_control_database_upgrades_from_every_version(tmp_path, version):
    path = tmp_path / 'auth.sqlite'
    conn = sqlite3.connect(path, isolation_level=None)
    conn.execute('PRAGMA foreign_keys = ON')
    conn.executescript(auth.SCHEMA)
    for number, script in enumerate(auth.MIGRATIONS[:version - 1], 2):
        conn.executescript(f'BEGIN;\n{script}\nPRAGMA user_version = {number};\nCOMMIT;')
    conn.execute('PRAGMA user_version = %d' % version)
    conn.execute("INSERT INTO users (username, display_name, password_hash, system_role) VALUES ('old', 'Old', ?, 'USER')",
                 (auth.hash_password(PASSWORD),))
    conn.close()
    conn = auth.connect(path)
    assert conn.execute('PRAGMA user_version').fetchone()[0] == len(auth.MIGRATIONS) + 1
    assert auth.authenticate(conn, 'old', PASSWORD) is not None
    conn.close()
