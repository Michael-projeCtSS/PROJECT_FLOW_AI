"""Sprint 05 Connect web: admin-only source management, 10-step import wizard, upload limits, device cards ACL."""
import html
import json
import re
import sqlite3

import pytest

from test_connect import EQ_CFG, IO_CFG, eq_file, io_file, xlsx
from test_web import PASSWORD, login, make_client
from project_flow.web.demo_setup import prepare_demo


@pytest.fixture
def ws(tmp_path):
    return prepare_demo(tmp_path, password=PASSWORD)


def client_for(ws, username='admin', **overrides):
    client = make_client(ws, **overrides)
    assert login(client, username).status_code == 303
    return client


def token(client, url='/admin/sources?project=DEMO-C'):
    return re.search(r'name="csrf" value="([^"]+)"', client.get(url).text).group(1)


def state_of(page: str) -> dict:
    sha = re.search(r'name="sha" value="([0-9a-f]{64})"', page).group(1)
    config = html.unescape(re.search(r'name="config" value="([^"]*)"', page).group(1))
    return {'sha': sha, 'config': config}


def add_source(client, csrf, stype, name, owner='Automatyka', path=''):
    r = client.post('/admin/sources', data={'csrf': csrf, 'project_id': 'DEMO-C', 'type': stype, 'name': name, 'owner': owner,
                                            'path': path, 'priority': '100'})
    assert r.status_code == 303, r.text
    return r.headers['location'].rsplit('/', 1)[1].replace('%3A', ':')


def run_wizard(client, csrf, sid, raw, sheet, cfg):
    """Drive all wizard steps like a browser; field names follow the column order in the file."""
    url = f'/admin/sources/{sid}/import'
    page = client.post(f'{url}/upload', data={'csrf': csrf}, files={'file': ('plik.xlsx', raw, 'application/octet-stream')})
    assert page.status_code == 200 and 'Krok 4 z 10' in page.text, page.text[:500]
    st = state_of(page.text)
    page = client.post(url, data={'csrf': csrf, 'step': '4', 'sheet': sheet, 'action': 'next', **st})
    assert 'Krok 5 z 10' in page.text
    st = state_of(page.text)
    page = client.post(url, data={'csrf': csrf, 'step': '5', 'header_row': str(cfg['header_row']), 'action': 'next', **st})
    assert 'Krok 6 z 10' in page.text
    headers = re.findall(r'aria-label="Pole dla kolumny ([^"]+)"', page.text)
    by_header = {h.casefold(): spec for h, spec in cfg['columns'].items()}
    fields = {f'field__{i}': by_header.get(html.unescape(h).casefold(), {}).get('field', '') for i, h in enumerate(headers)}
    st = state_of(page.text)
    page = client.post(url, data={'csrf': csrf, 'step': '6', 'key': cfg['key'], 'action': 'next', **fields, **st})
    assert 'Krok 7 z 10' in page.text, page.text[:3000]
    types = {f'type__{i}': by_header[html.unescape(h).casefold()]['type'] for i, h in enumerate(headers) if html.unescape(h).casefold() in by_header}
    st = state_of(page.text)
    page = client.post(url, data={'csrf': csrf, 'step': '7', 'action': 'next', **types, **st})
    assert 'Krok 8 z 10' in page.text
    st = state_of(page.text)
    page = client.post(url, data={'csrf': csrf, 'step': '8', 'action': 'next', **st})
    assert 'Krok 9 z 10' in page.text
    st = state_of(page.text)
    page = client.post(url, data={'csrf': csrf, 'step': '9', 'action': 'next', **st})
    assert 'Krok 10 z 10' in page.text
    tok = re.search(r'name="token" value="([^"]+)"', page.text).group(1)
    st = state_of(page.text)
    return client.post(url, data={'csrf': csrf, 'step': '10', 'action': 'next', 'token': tok, **st})


def test_connect_admin_views_are_admin_only(ws):
    pm = client_for(ws, 'kierownik')
    for url in ('/admin/sources', '/admin/sources?project=DEMO-C', '/admin/templates', '/admin/sources/DEMO-C:tasks'):
        assert pm.get(url).status_code == 403, url
    csrf = token(pm, '/p/DEMO-C/dashboard')
    r = pm.post('/admin/sources/DEMO-C:tasks/import/upload', data={'csrf': csrf}, files={'file': ('a.xlsx', b'x', 'application/octet-stream')})
    assert r.status_code == 403
    admin = client_for(ws)
    page = admin.get('/admin/sources?project=DEMO-C')
    assert page.status_code == 200 and 'Harmonogram (Tasks)' in page.text and 'Dane aktualne' in page.text
    assert 'Źródła danych' in admin.get('/admin').text and 'Szablony importu' in admin.get('/admin').text


def test_upload_requires_csrf_and_respects_size_limit(ws):
    admin = client_for(ws)
    csrf = token(admin)
    sid = add_source(admin, csrf, 'Equipment', 'Lista urządzeń')
    r = admin.post(f'/admin/sources/{sid}/import/upload', data={'csrf': 'forged'}, files={'file': ('a.xlsx', eq_file(), 'application/octet-stream')})
    assert r.status_code == 403
    big = make_client(ws, max_upload=10_000)
    login(big, 'admin')
    r = big.post(f'/admin/sources/{sid}/import/upload', data={'csrf': token(big)}, files={'file': ('a.xlsx', b'0' * 20_000, 'application/octet-stream')})
    assert r.status_code == 413
    r = admin.post(f'/admin/sources/{sid}/import/upload', data={'csrf': csrf}, files={'file': ('a.xlsx', b'not a workbook', 'application/octet-stream')})
    assert r.status_code == 400 and 'XLSX' in r.text and 'Krok 3 z 10' in r.text
    r = admin.post(f'/admin/sources/{sid}/import/upload', data={'csrf': csrf}, files={'file': ('a.xlsm', eq_file(), 'application/octet-stream')})
    assert 'Wybierz plik .xlsx' in r.text


def test_primary_source_cannot_be_remapped(ws):
    admin = client_for(ws)
    assert admin.get('/admin/sources/DEMO-C:tasks/import').status_code == 400


def test_full_wizard_imports_and_cards_respect_acl(ws):
    admin = client_for(ws)
    csrf = token(admin)
    eq = add_source(admin, csrf, 'Equipment', 'Lista urządzeń')
    io = add_source(admin, csrf, 'IO List', 'Lista I/O', owner='Elektryka')
    done = run_wizard(admin, csrf, eq, eq_file(), 'Equipment', EQ_CFG)
    assert 'Zaimportowano: NEW' in done.text
    done = run_wizard(admin, csrf, io, io_file(), 'IO', IO_CFG)
    assert 'Zaimportowano: NEW' in done.text
    conn = sqlite3.connect(ws['auth_db'])
    saved = json.loads(conn.execute('SELECT config_json FROM data_sources WHERE source_id = ?', (eq,)).fetchone()[0])
    conn.close()
    assert saved['key'] == 'tag' and saved['columns']['Serial No']['type'] == 'text'
    r = admin.post('/admin/projects/DEMO-C/relations', data={'csrf': csrf, 'name': 'Urządzenie → I/O', 'cardinality': '1:N',
                                                             'from_source': eq, 'from_field': 'tag', 'to_source': io, 'to_field': 'device'})
    assert 'Dodano relację' in r.text
    pm = client_for(ws, 'kierownik')
    cards = pm.get('/p/DEMO-C/cards')
    assert cards.status_code == 200 and 'M-01' in cards.text and 'DI-2' in cards.text and '007' in cards.text
    automatyk = client_for(ws, 'automatyk')  # equipment records belong to Automatyka (source owner)
    page = automatyk.get('/p/DEMO-C/cards')
    assert 'M-01' in page.text and 'Diagnostyka powiązań' not in page.text
    zakupy = client_for(ws, 'zakupy')
    assert 'M-01' not in zakupy.get('/p/DEMO-C/cards').text
    assert client_for(ws, 'automatyk').get('/p/DEMO-A/cards').status_code == 403
    assert pm.get('/p/DEMO-C/dashboard').status_code == 200  # consolidated view keeps the existing pages working


def test_wizard_rejects_tampered_state_and_reports_invalid_mapping(ws):
    admin = client_for(ws)
    csrf = token(admin)
    sid = add_source(admin, csrf, 'Equipment', 'Lista urządzeń')
    url = f'/admin/sources/{sid}/import'
    page = admin.post(f'{url}/upload', data={'csrf': csrf}, files={'file': ('a.xlsx', eq_file(), 'application/octet-stream')})
    st = state_of(page.text)
    r = admin.post(url, data={'csrf': csrf, 'step': '4', 'sheet': 'Equipment', 'action': 'next', 'sha': '../../x', 'config': st['config']})
    assert 'Nieprawidłowy identyfikator pliku' in r.text
    r = admin.post(url, data={'csrf': csrf, 'step': '4', 'sheet': 'Nope', 'action': 'next', **st})
    assert 'Wybierz arkusz' in r.text
    r = admin.post(url, data={'csrf': csrf, 'step': '7', 'action': 'next', 'sha': st['sha'],
                              'config': '{"sheet": "Equipment", "header_row": 1, "columns": ["x"]}'})
    assert r.status_code == 400 and 'Uszkodzony stan kreatora' in r.text
    page = admin.post(url, data={'csrf': csrf, 'step': '4', 'sheet': 'Equipment', 'action': 'next', **st})
    page = admin.post(url, data={'csrf': csrf, 'step': '5', 'header_row': '1', 'action': 'next', **state_of(page.text)})
    r = admin.post(url, data={'csrf': csrf, 'step': '6', 'key': 'nope', 'field__0': 'tag', 'action': 'next', **state_of(page.text)})
    assert 'Krok 6 z 10' in r.text and 'identyfikator biznesowy' in r.text
    st = state_of(r.text)
    r = admin.post(url, data={'csrf': csrf, 'step': '10', 'token': 'forged', 'action': 'next', **st})
    assert 'Podgląd wygasł' in r.text or 'Wybierz identyfikator' in r.text


def test_extra_source_failure_keeps_project_views_and_is_reported(ws):
    admin = client_for(ws)
    csrf = token(admin)
    path = 'projects/DEMO-C/urzadzenia.xlsx'
    sid = add_source(admin, csrf, 'Equipment', 'Lista urządzeń', path=path)
    run_wizard(admin, csrf, sid, eq_file(), 'Equipment', EQ_CFG)
    (ws['root'] / path).parent.mkdir(parents=True, exist_ok=True)
    (ws['root'] / path).write_bytes(eq_file())
    r = admin.post(f'/admin/sources/{sid}/refresh', data={'csrf': csrf})
    assert 'UNCHANGED' in r.text
    (ws['root'] / path).unlink()
    r = admin.post('/admin/projects/DEMO-C/refresh', data={'csrf': csrf})
    assert 'Lista urządzeń: FAILED (SOURCE_UNAVAILABLE)' in r.text and 'Harmonogram (Tasks): UNCHANGED' in r.text
    pm = client_for(ws, 'kierownik')
    assert pm.get('/p/DEMO-C/dashboard').status_code == 200
    cards = pm.get('/p/DEMO-C/cards').text
    assert 'M-01' not in cards  # no older snapshot shown as current
    actions = [a for (a,) in sqlite3.connect(ws['auth_db']).execute('SELECT action FROM audit_log')]
    assert 'SOURCE_CREATED' in actions and 'SOURCE_IMPORTED' in actions and 'SOURCE_REFRESHED' in actions


def test_mapping_template_saved_in_wizard_is_listed(ws):
    admin = client_for(ws)
    csrf = token(admin)
    sid = add_source(admin, csrf, 'IO List', 'Lista I/O')
    url = f'/admin/sources/{sid}/import'
    page = admin.post(f'{url}/upload', data={'csrf': csrf}, files={'file': ('a.xlsx', io_file(), 'application/octet-stream')})
    page = admin.post(url, data={'csrf': csrf, 'step': '4', 'sheet': 'IO', 'action': 'next', **state_of(page.text)})
    page = admin.post(url, data={'csrf': csrf, 'step': '5', 'header_row': '1', 'action': 'next', **state_of(page.text)})
    assert 'value="io_tag"' in page.text and 'value="device"' in page.text  # EN header suggestions
    page = admin.post(url, data={'csrf': csrf, 'step': '6', 'key': 'io_tag', 'field__0': 'io_tag', 'field__1': 'device',
                                 'field__2': 'channel', 'action': 'next', **state_of(page.text)})
    page = admin.post(url, data={'csrf': csrf, 'step': '7', 'type__2': 'number', 'action': 'next', **state_of(page.text)})
    page = admin.post(url, data={'csrf': csrf, 'step': '8', 'action': 'next', **state_of(page.text)})
    page = admin.post(url, data={'csrf': csrf, 'step': '9', 'action': 'save_template', 'template_name': 'Lista I/O standard',
                                 **state_of(page.text)})
    assert 'Zapisano szablon w wersji v1' in page.text
    listing = admin.get('/admin/templates').text
    assert 'Lista I/O standard' in listing and 'io_tag' in listing


def test_polish_headers_with_title_row_are_suggested(ws):
    admin = client_for(ws)
    csrf = token(admin)
    sid = add_source(admin, csrf, 'Documents', 'Rejestr dokumentacji')
    raw = xlsx('Dokumenty', ['Nr dokumentu', 'Tytuł', 'Rewizja', 'Status'], [['E-100', 'Schemat', 'A', 'Zatwierdzony']], title='Rejestr')
    url = f'/admin/sources/{sid}/import'
    page = admin.post(f'{url}/upload', data={'csrf': csrf}, files={'file': ('a.xlsx', raw, 'application/octet-stream')})
    page = admin.post(url, data={'csrf': csrf, 'step': '4', 'sheet': 'Dokumenty', 'action': 'next', **state_of(page.text)})
    page = admin.post(url, data={'csrf': csrf, 'step': '5', 'header_row': '2', 'action': 'next', **state_of(page.text)})
    for field in ('doc_id', 'title', 'revision', 'status'):
        assert f'value="{field}"' in page.text
