"""Demo workspace for the web application: fresh synthetic data in a new folder (never overwrites a user database)."""
from __future__ import annotations

import json
import secrets
import shutil
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .. import demo
from ..store import connect, ingest_project
from . import auth

REPO_FIXTURES = Path(__file__).resolve().parents[2] / 'fixtures'
DEMO_USERS = {  # role-based synthetic accounts, no real people
    'kierownik': ('Kierownik projektu', 'USER', {'DEMO-C': 'PROJECT_MANAGER', 'DEMO-A': 'PROJECT_MANAGER'}),
    'elektryk': ('Projektant elektryk', 'USER', {'DEMO-C': 'ELECTRICAL_ENGINEERING'}),
    'automatyk': ('Programista automatyk', 'USER', {'DEMO-C': 'AUTOMATION_ENGINEERING'}),
    'zakupy': ('Specjalista ds. zakupów', 'USER', {'DEMO-C': 'PURCHASING'}),
    'monter': ('Brygadzista montażu', 'USER', {'DEMO-C': 'ASSEMBLY'}),
    'admin': ('Administrator systemu', 'ADMIN', {}),
}


def prepare_demo(base: Path, password: str | None = None) -> dict:
    """Run the DEMO-C scenario (P02/P03), add the P00 DEMO-A fixture and create demo accounts.
    Without `password` every account gets its own random password (returned once, written to the workspace)."""
    workdir = base / datetime.now(timezone.utc).strftime('session-%Y%m%d-%H%M%S-%f')
    demo.run_demo(workdir)
    root = workdir / 'fixtures'
    shutil.copy(REPO_FIXTURES / 'projects' / 'DEMO-A.xlsx', root / 'projects' / 'DEMO-A.xlsx')
    registry = json.loads((root / 'registry.json').read_text(encoding='utf-8'))
    registry['projects'].append({'project_id': 'DEMO-A', 'workbook': 'projects/DEMO-A.xlsx',
                                 'authorized_senders': ['customer-a@example.com']})
    (root / 'registry.json').write_text(json.dumps(registry, ensure_ascii=False, indent=2), encoding='utf-8')
    conn = connect(workdir / 'demo.sqlite')
    ingest_project(conn, root, 'DEMO-A', demo.AS_OF, demo.REPORT_NOW - timedelta(hours=1))
    conn.close()
    aconn = auth.connect(workdir / 'web_auth.sqlite')
    users = {}
    for username, (display, system_role, projects) in DEMO_USERS.items():
        users[username] = password or secrets.token_urlsafe(12)
        auth.create_user(aconn, username, display, users[username], system_role, projects)
    aconn.close()
    if password is None:
        lines = [f'{u}\t{p}' for u, p in users.items()]
        (workdir / 'demo-credentials.txt').write_text('\n'.join(['login\thaslo'] + lines) + '\n', encoding='utf-8')
    return {'workdir': workdir, 'data_db': workdir / 'demo.sqlite', 'auth_db': workdir / 'web_auth.sqlite',
            'root': root, 'users': users}
