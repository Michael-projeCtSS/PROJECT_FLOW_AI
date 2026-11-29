"""Sprint 08 / ETAP G: Integration Center — one page with every area, honest states only (never "połączona" without
verification; a Graph token is "poświadczenia poprawne"; synthetic mail is "syntetyczna"), unavailable actions marked
with a reason, every action link works, administrator only."""
import re

import httpx
import pytest

from test_ai_providers import Server, connect as ai_connect, hermetic  # noqa: F401
from test_approvals import NOW, dbs, user  # noqa: F401
from test_live_sources import CLIENT, Graph, SECRET, TENANT
from test_web import PASSWORD, login, make_client
from project_flow import graph, integrations, mailcenter, source_io
from project_flow.web.demo_setup import prepare_demo

AREAS = ('ai', 'excel', 'sharepoint', 'network', 'mail', 'scheduler', 'automation', 'backup', 'security', 'diagnostics')


@pytest.fixture
def ws(tmp_path, monkeypatch):
    monkeypatch.delenv('PROJECT_FLOW_AI_GRAPH_CLIENT_SECRET', raising=False)
    ws = prepare_demo(tmp_path, password=PASSWORD, include_demo_d=True)
    make_client(ws)
    return ws


def states(page: str) -> dict:
    return dict(re.findall(r'id="state-([a-z]+)">([^<]+)<', page))


def admin_page(ws):
    admin = make_client(ws)
    login(admin, 'admin')
    return admin, admin.get('/admin/integrations').text


def test_fresh_installation_shows_only_honest_states(ws):
    pm = make_client(ws)
    login(pm, 'kierownik')
    assert pm.get('/admin/integrations').status_code == 403
    _, page = admin_page(ws)
    s = states(page)
    assert tuple(s) == AREAS
    assert s['ai'] == 'tryb lokalny (bez modelu)' and s['sharepoint'] == 'nieskonfigurowana' and s['network'] == 'nieskonfigurowana'
    assert s['mail'] == 'wyłączona' and s['scheduler'] == 'wstrzymany (kill switch)' and s['automation'] == 'wstrzymany (kill switch)'
    assert s['backup'] == 'niedostępne w tym trybie' and 'połączona' not in s.values()
    assert 'aria-disabled="true"' in page and 'niedostępne: tylko w trybie LOCAL/TEST' in page


def test_states_follow_verified_configuration_only(ws, monkeypatch):
    ctl, data = dbs(ws)
    ai_connect(ctl, monkeypatch, Server())  # deliberate, verified test over a mock transport
    monkeypatch.setenv('PROJECT_FLOW_AI_GRAPH_CLIENT_SECRET', SECRET)
    monkeypatch.setattr(graph, 'transport_for', lambda: httpx.MockTransport(Graph(b'')))
    source_io.save_graph(ctl, user(ctl, 'admin'), {'tenant_id': TENANT, 'client_id': CLIENT, 'enabled': '1'}, NOW)
    source_io.test_graph(ctl, user(ctl, 'admin'), NOW)
    mailcenter.save_settings(ctl, user(ctl, 'admin'), {'provider': 'synthetic', 'enabled': '1', 'retention_days': '90'}, NOW)
    mailcenter.sync(ctl, NOW)
    s = states(admin_page(ws)[1])
    assert s['ai'] == 'połączona'                       # verified by a deliberate test of exactly this configuration
    assert s['sharepoint'] == 'poświadczenia poprawne'  # a token is not access to a site or a file
    assert s['mail'] == 'syntetyczna (demonstracja)'    # never "połączona" for synthetic messages
    ctl.execute("UPDATE ai_settings SET model = 'claude-sonnet-5-5'")
    assert states(admin_page(ws)[1])['ai'] == 'gotowa do testu'


def test_failed_source_read_is_reported_as_an_error(ws):
    from pathlib import Path
    from types import SimpleNamespace
    from project_flow import control
    ctl, data = dbs(ws)
    cfg = SimpleNamespace(scheduler_thread=False, home=None, bind_host='127.0.0.1', mode='DEMO')
    sections = {s['key']: s for s in integrations.overview(ctl, data, cfg, NOW)}
    assert sections['excel']['code'] == 'READ_OK'  # the demo sources were read successfully
    src = next(s for s in control.sources(ctl, 'DEMO-D') if s['source_id'] == 'DEMO-D:io-list')
    (Path(ws['root']) / src['path']).unlink()
    source_io.refresh(ctl, data, Path(ws['root']), src, NOW.date(), NOW, None, None)
    s = states(admin_page(ws)[1])
    assert s['excel'] == 'błąd'
    assert 'DEMO-D · Lista I/O' in admin_page(ws)[1]


def test_every_action_link_works_for_the_administrator(ws):
    admin, page = admin_page(ws)
    content = page.split('<main', 1)[1] if '<main' in page else page
    hrefs = sorted(set(re.findall(r'<a class="btn" href="(/[^"]*)"', content)))
    assert len(hrefs) >= 9 and 'wymaga roli kierownika projektu lub uprawnienia MAIL_TRIAGE' in content  # no dead link offered
    for href in hrefs:
        assert admin.get(href).status_code == 200, href
