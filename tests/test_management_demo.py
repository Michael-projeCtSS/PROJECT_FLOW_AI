"""Sprint 10 / ETAP I: the management demo (DEMO-F as a presentation) — isolated directory with a marker, DEMO banner
and synthetic accounts, the key screens for a 5-minute walkthrough, and a reset that refuses anything that is not
that demo directory (LOCAL data can never be touched)."""
import json
import re

import pytest
from fastapi.testclient import TestClient

from project_flow import demo_f, ops, runtime_control
from project_flow.web.app import WebConfig, create_app


@pytest.fixture(scope='module')
def demo_home(tmp_path_factory):
    home = tmp_path_factory.mktemp('mgmt') / 'ProjectFlowAI-Demo'
    steps = demo_f.prepare_home(home)
    assert len(steps) == 11 and demo_f.is_demo_home(home) and (home / 'demo-report.md').exists()
    return home


def client_for(home):
    lay, conf = ops.prepare(home, 'LOCAL')
    app = create_app(WebConfig(data_db=lay.data_db, auth_db=lay.auth_db, root=lay.root, clock=lambda: demo_f.NOW, demo=True, mode='DEMO',
                               home=lay.home, demo_accounts={u: demo_f.USER_PASSWORD for u in demo_f.USERS}))
    return TestClient(app, base_url='http://127.0.0.1')


def login(client, username):
    page = client.get('/login').text
    token = re.search(r'name="csrf" value="([^"]+)"', page).group(1)
    assert client.post('/login', data={'csrf': token, 'username': username, 'password': demo_f.USER_PASSWORD}, follow_redirects=False).status_code == 303


def test_walkthrough_screens_for_management(demo_home):
    client = client_for(demo_home)
    page = client.get('/login').text
    assert 'Demonstracja — dane syntetyczne' in page and 'f-kierownik' in page
    login(client, 'f-kierownik')
    pid = demo_f.PROJECT
    dash = client.get(f'/p/{pid}/dashboard').text
    assert 'Tryb demonstracyjny' in dash and 'dane syntetyczne' in dash
    for marker in ('Wymaga reakcji', 'Blokady między działami', 'Zadania dodatkowe', 'Decyzje do podjęcia'):
        assert marker in dash, marker
    assert 'P1-AS-01' in client.get(f'/p/{pid}/project').text  # assembly at risk after the delayed VFD
    assert 'T-FAT-02' in client.get(f'/p/{pid}/tests').text and 'ZM-P1-02' in client.get(f'/p/{pid}/changes').text
    assert 'Centrum informacji' in client.get(f'/p/{pid}/notifications').text
    assert '009101' in client.get(f'/p/{pid}/materials').text


def test_prepare_refuses_a_directory_with_other_data(tmp_path):
    local, _ = ops.prepare(tmp_path / 'LOCAL', 'LOCAL')  # a real LOCAL data directory
    before = sorted(p.name for p in local.home.iterdir())
    with pytest.raises(demo_f.DemoError, match='nie jest pustym katalogiem demonstracji'):
        demo_f.prepare_home(local.home)
    with pytest.raises(demo_f.DemoError, match='brak znacznika'):
        demo_f.reset_home(local.home)
    assert sorted(p.name for p in local.home.iterdir()) == before


def test_reset_rebuilds_only_the_demo_and_refuses_while_running(demo_home, tmp_path):
    local, _ = ops.prepare(tmp_path / 'LOCAL', 'LOCAL')
    config_before = local.config.read_bytes()
    (demo_home / 'runtime.json').write_text('{}', encoding='utf-8')
    with pytest.raises(demo_f.DemoError, match='działa'):
        demo_f.reset_home(demo_home)
    (demo_home / 'runtime.json').unlink()
    (demo_home / 'projects' / demo_f.PROJECT / 'notatka-uzytkownika.txt').write_text('zmiana w demo', encoding='utf-8')
    assert demo_f.main(['--reset-home', str(demo_home)]) == 0
    assert not (demo_home / 'projects' / demo_f.PROJECT / 'notatka-uzytkownika.txt').exists() and demo_f.is_demo_home(demo_home)
    assert local.config.read_bytes() == config_before  # LOCAL data untouched


def test_management_demo_server_entry(tmp_path, monkeypatch):
    import uvicorn
    from project_flow.web.__main__ import main as web_main
    seen = {}

    def fake_run(server, *a, **k):
        seen['runtime'] = runtime_control.read_runtime(tmp_path / 'demo')
    monkeypatch.setattr(uvicorn.Server, 'run', fake_run)
    assert web_main(['--demo-management', '--home', str(tmp_path / 'demo')]) == 0
    assert seen['runtime']['mode'] == 'DEMO' and seen['runtime']['host'] == '127.0.0.1' and demo_f.is_demo_home(tmp_path / 'demo')
    local, _ = ops.prepare(tmp_path / 'local', 'LOCAL')
    assert web_main(['--demo-management', '--home', str(local.home)]) == 2  # never a LOCAL directory
