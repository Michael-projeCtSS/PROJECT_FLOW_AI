"""Sprint 08 / ETAP D: live Excel sources — approved folders and real paths, Excel lock, write in progress, partial
download, structure change and renamed columns, missing network, large files, revoked access, identical re-read,
SharePoint through a mocked Microsoft Graph (no tenant is contacted), state honesty, UI with CSRF."""
import ast
import json
import os
import random
import re
import shutil
from types import SimpleNamespace
from datetime import timedelta
from pathlib import Path

import httpx
import openpyxl
import pytest

from test_approvals import NOW, dbs, user  # noqa: F401
from test_web import PASSWORD, login, make_client
from project_flow import connect, control, graph, secret_store, source_io
from project_flow.web.demo_setup import prepare_demo

SID = 'DEMO-D:io-list'
SECRET = 'graph-client-secret-TEST-0123456789'
TENANT, CLIENT = '11111111-2222-3333-4444-555555555555', '66666666-7777-8888-9999-000000000000'
DRIVE = 'b!' + 'A1b2C3d4' * 4


@pytest.fixture(autouse=True)
def hermetic(monkeypatch):
    monkeypatch.setattr(secret_store, '_windows_read', lambda target: None)
    monkeypatch.delenv('PROJECT_FLOW_AI_GRAPH_CLIENT_SECRET', raising=False)


@pytest.fixture
def ws(tmp_path):
    ws = prepare_demo(tmp_path / 'app', password=PASSWORD, include_demo_d=True)
    make_client(ws)
    return ws


def src(ctl):
    return connect.source(ctl, SID)


def local_file(ws) -> Path:
    return Path(ws['root']) / src(dbs(ws)[0])['path']


def as_network(ws, tmp_path, name='lista-io.xlsx') -> Path:
    """Approve a folder outside the application, copy the workbook there and point the source at it."""
    ctl, _ = dbs(ws)
    share = tmp_path / 'share' / 'Projekty'
    share.mkdir(parents=True, exist_ok=True)
    shutil.copy(local_file(ws), share / name)
    rid = source_io.add_root(ctl, user(ctl, 'admin'), Path(ws['root']), 'Udział projektów', str(tmp_path / 'share'), NOW)
    s = src(ctl)
    connect.update_source(ctl, user(ctl, 'admin'), Path(ws['root']), SID, {
        'name': s['name'], 'owner': s['owner'] or '', 'priority': str(s['priority']), 'active': '1', 'location_kind': 'NETWORK',
        'root_id': str(rid), 'relative': f'Projekty/{name}', 'refresh_minutes': '0'})
    return share / name


def refresh(ws, **kw):
    ctl, data = dbs(ws)
    return source_io.refresh(ctl, data, Path(ws['root']), src(ctl), NOW.date(), kw.pop('now', NOW), None, None, **kw)


def checks(ws):
    return dbs(ws)[1].execute('SELECT outcome, error_code FROM source_checks WHERE source_id = ? ORDER BY id', (SID,)).fetchall()


def test_approved_folder_policy(ws, tmp_path):
    ctl, _ = dbs(ws)
    app = Path(ws['root'])
    outside = tmp_path / 'outside'
    outside.mkdir()
    for bad in ('relative/folder', 'C:\\', 'C:\\Windows', 'C:\\Windows\\System32', 'C:\\Users', 'C:\\Users\\someone', str(app), str(app / 'projects'), str(tmp_path / 'missing'),
                str(outside / '..' / 'outside'), '\\\\serwer'):
        with pytest.raises(source_io.SourceError):
            source_io.validate_root(app, bad)
    assert source_io.validate_root(app, str(outside)) == str(outside.resolve())
    with pytest.raises(control.ControlError):
        source_io.add_root(ctl, user(ctl, 'kierownik'), app, 'X', str(outside), NOW)
    source_io.add_root(ctl, user(ctl, 'admin'), app, 'Zewnętrzny', str(outside), NOW)
    with pytest.raises(source_io.SourceError) as err:
        source_io.add_root(ctl, user(ctl, 'admin'), app, 'Inna nazwa', str(outside), NOW)
    assert 'już istnieje' in err.value.message
    assert ctl.execute("SELECT count(*) FROM audit_log WHERE action = 'SOURCE_ROOT_ADDED'").fetchone()[0] == 1
    for rel in ('../x.xlsx', 'C:/x.xlsx', 'a/~$x.xlsx', 'a/x.xls', '', 'a//x.xlsx', '/abs/x.xlsx'):
        with pytest.raises(source_io.SourceError, match='PATH_REJECTED'):
            source_io.validate_relative(rel)


def test_network_source_identical_reread_and_change(ws, tmp_path):
    path = as_network(ws, tmp_path)
    ctl, data = dbs(ws)
    snapshots = data.execute('SELECT count(*) FROM snapshots WHERE source_id = ?', (SID,)).fetchone()[0]
    r = refresh(ws)
    assert r['outcome'] == 'UNCHANGED' and source_io.status(ctl, SID)['outcome'] == 'UNCHANGED'  # same content, other location
    assert data.execute('SELECT count(*) FROM snapshots WHERE source_id = ?', (SID,)).fetchone()[0] == snapshots  # no new snapshot
    wb = openpyxl.load_workbook(path)
    sheet = wb['IO list']
    sheet.cell(row=2, column=2).value = 'M-999'
    wb.save(path)
    r = refresh(ws, now=NOW + timedelta(minutes=5))
    assert r['outcome'] in ('NEW', 'REACTIVATED') and source_io.status(ctl, SID)['sha'] == connect.file_sha(path.read_bytes())
    assert 'Udział projektów' in source_io.describe(ctl, src(ctl))


def test_path_escape_disabled_root_and_symlink_are_rejected(ws, tmp_path):
    as_network(ws, tmp_path)
    ctl, _ = dbs(ws)
    with pytest.raises(source_io.SourceError, match='PATH_REJECTED'):
        source_io.read_file(tmp_path / 'share', '../app/projects/DEMO-D/lista-io.xlsx')
    link = tmp_path / 'share' / 'Projekty' / 'link.xlsx'
    try:
        link.symlink_to(local_file(ws))
    except OSError:
        pass  # creating symlinks needs a privilege on Windows; the resolve check is covered by the escape case above
    else:
        with pytest.raises(source_io.SourceError, match='PATH_REJECTED'):
            source_io.read_file(tmp_path / 'share', 'Projekty/link.xlsx')
    rid = ctl.execute('SELECT id FROM source_roots').fetchone()[0]
    source_io.set_root_active(ctl, user(ctl, 'admin'), rid, False)
    r = refresh(ws)
    assert r['outcome'] == 'FAILED' and r['error_code'] == 'PATH_REJECTED' and checks(ws)[-1] == ('FAILED', 'PATH_REJECTED')


def test_excel_lock_is_deferred_then_escalated(ws, tmp_path, monkeypatch):
    path = as_network(ws, tmp_path)
    before = len(checks(ws))
    (path.parent / ('~$' + path.name)).write_bytes(b'owner')
    r = refresh(ws)
    assert r['outcome'] == 'UNCHANGED' and 'otwarty w Excelu' in r['detail']  # readable: the last saved version is used

    def locked(*a, **k):
        raise PermissionError('sharing violation')
    monkeypatch.setattr(source_io, 'open', locked, raising=False)
    results = [refresh(ws, now=NOW + timedelta(minutes=i)) for i in range(1, 4)]
    assert [x['outcome'] for x in results] == ['DEFERRED', 'DEFERRED', 'FAILED'] and results[0]['error_code'] == 'SOURCE_LOCKED'
    assert len(checks(ws)) == before + 2 and checks(ws)[-1] == ('FAILED', 'SOURCE_LOCKED')  # only the escalation is a failure
    (path.parent / ('~$' + path.name)).unlink()
    r = refresh(ws, now=NOW + timedelta(minutes=10))
    assert r['outcome'] == 'FAILED' and r['error_code'] == 'ACCESS_DENIED'  # no lock file: revoked access, recorded at once


def test_write_in_progress_and_truncated_file(ws, tmp_path, monkeypatch):
    path = as_network(ws, tmp_path)
    ctl, _ = dbs(ws)
    real_stat, calls = os.stat, []

    def growing(target):  # another program is still writing: size and time change between the two checks
        st = real_stat(target)
        calls.append(1)
        return SimpleNamespace(st_size=st.st_size + len(calls), st_mtime_ns=st.st_mtime_ns + len(calls), st_mtime=st.st_mtime)
    monkeypatch.setattr(source_io, 'os', SimpleNamespace(stat=growing))
    assert refresh(ws)['error_code'] == 'SOURCE_INCOMPLETE' and source_io.status(ctl, SID)['outcome'] == 'DEFERRED'
    later = source_io.real_clock() + timedelta(minutes=31)
    monkeypatch.setattr(source_io, 'real_clock', lambda: later)  # deferrals run on the real clock (L07)
    r = refresh(ws)  # deferred longer than allowed -> failure
    assert r['outcome'] == 'FAILED' and r['error_code'] == 'SOURCE_INCOMPLETE'
    monkeypatch.undo()
    raw = path.read_bytes()
    path.write_bytes(raw[: len(raw) // 2])  # interrupted copy
    assert refresh(ws, now=NOW + timedelta(minutes=40))['error_code'] == 'SOURCE_INCOMPLETE'
    path.write_bytes(raw)
    assert refresh(ws, now=NOW + timedelta(minutes=50))['outcome'] in ('UNCHANGED', 'NEW', 'REACTIVATED')


def test_structure_change_and_renamed_column_need_a_new_mapping(ws, tmp_path):
    path = as_network(ws, tmp_path)
    ctl, _ = dbs(ws)
    version = src(ctl)['mapping_version']
    wb = openpyxl.load_workbook(path)
    header = next(c for row in wb['IO list'].iter_rows(max_row=10) for c in row if c.value == 'Signal type')
    header.value = 'Signal kind'  # 'Signal type' renamed
    wb.save(path)
    r = refresh(ws)
    assert r['outcome'] == 'FAILED' and r['error_code'] == 'STRUCTURE_CHANGED'
    assert '„Signal type” → podobna: „Signal kind”' in r['detail'] and src(ctl)['mapping_version'] == version  # never re-mapped
    wb['IO list'].title = 'IO-2026'
    wb.save(path)
    assert 'brak arkusza „IO list”' in refresh(ws, now=NOW + timedelta(minutes=1))['detail']


def test_large_missing_no_network(ws, tmp_path):
    path = as_network(ws, tmp_path)
    with path.open('wb') as stream:
        stream.truncate(connect.MAX_FILE + 1)
    r = refresh(ws)
    assert r['error_code'] == 'SOURCE_TOO_LARGE'
    path.unlink()
    assert refresh(ws, now=NOW + timedelta(minutes=1))['error_code'] == 'SOURCE_UNAVAILABLE'
    shutil.rmtree(tmp_path / 'share')  # the share is gone (no network)
    r = refresh(ws, now=NOW + timedelta(minutes=2))
    assert r['outcome'] == 'FAILED' and r['error_code'] == 'NETWORK_UNAVAILABLE'
    ctl, data = dbs(ws)
    entry = next(e for e in control.registry(ctl) if e['project_id'] == 'DEMO-D')
    ps = connect.project_state(data, entry, '2026-11-28T11:00:00Z')
    assert ps['status'] != 'FULL'  # an unavailable source is never silently replaced by older data


def test_refresh_interval_per_source(ws, tmp_path, monkeypatch):
    as_network(ws, tmp_path)
    ctl, _ = dbs(ws)
    ctl.execute('UPDATE data_sources SET refresh_minutes = 60 WHERE source_id = ?', (SID,))
    refresh(ws)
    start = source_io.real_clock()
    monkeypatch.setattr(source_io, 'real_clock', lambda: start + timedelta(minutes=30))
    assert not source_io.due(ctl, src(ctl))  # the interval runs on the real clock (L07)
    monkeypatch.setattr(source_io, 'real_clock', lambda: start + timedelta(minutes=61))
    assert source_io.due(ctl, src(ctl))


# --- SharePoint through Microsoft Graph (mock) -------------------------------------------------------------------

def naive_quickxor(data: bytes) -> str:
    import base64
    vector = 0
    for i, byte in enumerate(data):
        for bit in range(8):
            if byte >> bit & 1:
                vector ^= 1 << ((i * 11 + bit) % 160)
    vector ^= len(data) << 96
    return base64.b64encode(vector.to_bytes(20, 'little')).decode()


def test_quickxorhash_matches_the_bitwise_definition():
    assert graph.quickxorhash(b'') == 'A' * 27 + '='
    rng = random.Random(7)
    for size in (1, 19, 20, 159, 160, 161, 1000, 4321):
        data = bytes(rng.randrange(256) for _ in range(size))
        assert graph.quickxorhash(data) == naive_quickxor(data)


class Graph:
    """Mock Microsoft Graph + Entra token endpoint + SharePoint download host. Records every request."""

    def __init__(self, raw: bytes, **faults):
        self.raw, self.faults, self.seen, self.etag = raw, faults, [], '"{E1},1"'

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.seen.append(request)
        f = self.faults
        url = str(request.url)
        if url.startswith(graph.LOGIN):
            if f.get('token') == 401:
                return httpx.Response(401, json={'error': 'invalid_client'})
            return httpx.Response(200, json={'token_type': 'Bearer', 'expires_in': 3599, 'access_token': 'eyJ.mock.token'})
        if f.get('network'):
            raise httpx.ConnectError('down', request=request)
        retry_after = {'retry-after': f.get('retry_after', '30')}
        if url.startswith(graph.GRAPH + '/sites/'):  # site lookup (L06)
            if f.get('site'):
                return httpx.Response(f['site'])
            return httpx.Response(200, json={'id': 'contoso.sharepoint.com,1111aaaa,2222bbbb', 'displayName': 'Projekty'})
        if url.startswith(graph.GRAPH) and re.search(r'/drives/[^/?]+(\?|$)', url):  # library lookup (L06)
            if f.get('library'):
                return httpx.Response(f['library'])
            return httpx.Response(200, json={'id': DRIVE, 'name': 'Dokumenty', 'sharePointIds': {'siteId': 'contoso.sharepoint.com,1111aaaa,2222bbbb'}})
        if url.startswith(graph.GRAPH) and url.endswith('/content'):
            if f.get('status'):
                return httpx.Response(f['status'], headers=retry_after)
            return httpx.Response(302, headers={'location': f.get('redirect', 'https://contoso.sharepoint.com/_layouts/15/download.aspx?t=abc')})
        if url.startswith(graph.GRAPH):
            if f.get('status'):
                return httpx.Response(f['status'], headers=retry_after)
            etag = self.etag
            if f.get('changed') and sum(str(r.url).endswith(':') or '/items/' in str(r.url) and not str(r.url).endswith('/content')
                                        for r in self.seen if str(r.url).startswith(graph.GRAPH)) > 1:
                etag = '"{E1},2"'
            return httpx.Response(200, json={'id': '01ABCDEFGHIJKLMN', 'name': 'lista-io.xlsx', 'eTag': etag,
                                             'size': f.get('size', len(self.raw)), 'file': {'hashes': {'quickXorHash': f.get(
                                                 'hash', graph.quickxorhash(self.raw))}}})
        assert 'authorization' not in request.headers  # the bearer token never goes to the download host
        return httpx.Response(200, content=self.raw[: f['cut']] if f.get('cut') else self.raw)


def as_sharepoint(ws, monkeypatch, mock: Graph):
    ctl, _ = dbs(ws)
    admin = user(ctl, 'admin')
    monkeypatch.setenv('PROJECT_FLOW_AI_GRAPH_CLIENT_SECRET', SECRET)
    monkeypatch.setattr(graph, 'transport_for', lambda: httpx.MockTransport(mock))
    source_io.save_graph(ctl, admin, {'tenant_id': TENANT, 'client_id': CLIENT, 'enabled': '1'}, NOW)
    state = source_io.test_graph(ctl, admin, NOW)
    s = src(ctl)
    connect.update_source(ctl, admin, Path(ws['root']), SID, {
        'name': s['name'], 'owner': s['owner'] or '', 'priority': str(s['priority']), 'active': '1', 'location_kind': 'SHAREPOINT',
        'drive_id': DRIVE, 'item_path': 'Projekty/DEMO-D/lista-io.xlsx', 'refresh_minutes': '15'})
    return state


def test_sharepoint_source_reads_with_integrity_checks(ws, monkeypatch):
    mock = Graph(local_file(ws).read_bytes())
    assert as_sharepoint(ws, monkeypatch, mock)['code'] == 'CREDENTIALS_OK'  # L06: a token proves credentials only
    r = refresh(ws)
    assert r['outcome'] == 'UNCHANGED'  # identical workbook, new location
    token = next(r for r in mock.seen if str(r.url).startswith(graph.LOGIN))
    body = token.content.decode()
    assert 'grant_type=client_credentials' in body and 'scope=https%3A%2F%2Fgraph.microsoft.com%2F.default' in body
    assert {r.method for r in mock.seen} <= {'GET', 'POST'} and all(r.method == 'GET' for r in mock.seen if str(r.url).startswith(graph.GRAPH))
    assert any('/root:/Projekty/DEMO-D/lista-io.xlsx:' in str(r.url) for r in mock.seen)
    ctl, data = dbs(ws)
    assert source_io.status(ctl, SID)['version'] == '"{E1},1"'
    dumps = '\n'.join(ctl.iterdump()) + '\n'.join(data.iterdump())
    assert SECRET not in dumps and 'eyJ.mock.token' not in dumps


@pytest.mark.parametrize('faults, outcome, code', [
    ({'cut': 100}, 'FAILED', 'SOURCE_PARTIAL'),
    ({'hash': 'AAAAAAAAAAAAAAAAAAAAAAAAAAA='}, 'FAILED', 'SOURCE_PARTIAL'),
    ({'changed': True}, 'DEFERRED', 'SOURCE_INCOMPLETE'),
    ({'status': 429}, 'DEFERRED', 'SOURCE_THROTTLED'),
    ({'status': 403}, 'FAILED', 'ACCESS_DENIED'),
    ({'status': 404}, 'FAILED', 'SOURCE_UNAVAILABLE'),
    ({'redirect': 'https://evil.example/x'}, 'FAILED', 'DOWNLOAD_REJECTED'),
    ({'redirect': 'http://contoso.sharepoint.com/x'}, 'FAILED', 'DOWNLOAD_REJECTED'),
    ({'network': True}, 'FAILED', 'NETWORK_UNAVAILABLE'),
    ({'size': 50 * 1024 * 1024}, 'FAILED', 'SOURCE_TOO_LARGE'),
])
def test_sharepoint_failures(ws, monkeypatch, faults, outcome, code):
    mock = Graph(local_file(ws).read_bytes())
    as_sharepoint(ws, monkeypatch, mock)
    mock.faults = faults
    r = refresh(ws)
    assert (r['outcome'], r['error_code']) == (outcome, code)
    if code == 'SOURCE_TOO_LARGE':
        assert not any(str(x.url).endswith('/content') for x in mock.seen)  # refused before downloading


def test_graph_state_is_honest_and_needs_admin(ws, monkeypatch):
    ctl, _ = dbs(ws)
    admin = user(ctl, 'admin')
    assert source_io.graph_state(ctl)['code'] == 'NOT_CONFIGURED'
    with pytest.raises(source_io.SourceError) as err:
        source_io.save_graph(ctl, admin, {'tenant_id': 'contoso.onmicrosoft.com', 'client_id': CLIENT, 'enabled': '1'}, NOW)
    assert 'GUID' in err.value.message
    monkeypatch.setenv('PROJECT_FLOW_AI_GRAPH_CLIENT_SECRET', SECRET)
    source_io.save_graph(ctl, admin, {'tenant_id': TENANT, 'client_id': CLIENT, 'enabled': '0'}, NOW)
    assert source_io.graph_state(ctl)['code'] == 'DISABLED'
    source_io.save_graph(ctl, admin, {'tenant_id': TENANT, 'client_id': CLIENT, 'enabled': '1'}, NOW)
    assert source_io.graph_state(ctl)['code'] == 'READY_TO_TEST'
    monkeypatch.setattr(graph, 'transport_for', lambda: httpx.MockTransport(Graph(b'', token=401)))
    assert source_io.test_graph(ctl, admin, NOW)['code'] == 'NO_PERMISSION'
    monkeypatch.setattr(graph, 'transport_for', lambda: httpx.MockTransport(Graph(b'')))
    assert source_io.test_graph(ctl, admin, NOW)['code'] == 'CREDENTIALS_OK'
    source_io.save_graph(ctl, admin, {'tenant_id': TENANT, 'client_id': '66666666-7777-8888-9999-000000000001', 'enabled': '1'}, NOW)
    assert source_io.graph_state(ctl)['code'] == 'READY_TO_TEST'  # another app registration must be verified again
    with pytest.raises(control.ControlError):
        source_io.test_graph(ctl, user(ctl, 'kierownik'), NOW)


def test_locations_ui_admin_csrf_and_source_form(ws, tmp_path):
    pm = make_client(ws)
    login(pm, 'kierownik')
    assert pm.get('/admin/source-locations').status_code == 403
    admin = make_client(ws)
    login(admin, 'admin')
    page = admin.get('/admin/source-locations').text
    token = re.search(r'name="csrf" value="([^"]+)"', page).group(1)
    assert re.search(r'id="graph-state">([^<]+)<', page).group(1) == 'nieskonfigurowana' and 'Sites.Selected' in page
    assert admin.post('/admin/source-locations/roots', data={'csrf': 'forged', 'name': 'X', 'path': str(tmp_path)}).status_code == 403
    r = admin.post('/admin/source-locations/roots', data={'csrf': token, 'name': 'System', 'path': 'C:\\Windows'})
    assert r.status_code == 400 and 'folderów systemowych' in r.text
    share = tmp_path / 'share'
    share.mkdir()
    r = admin.post('/admin/source-locations/roots', data={'csrf': token, 'name': 'Udział', 'path': str(share)})
    assert r.status_code == 200 and 'Dodano zatwierdzony folder' in r.text
    shutil.copy(local_file(ws), share / 'lista-io.xlsx')
    ctl, _ = dbs(ws)
    rid = ctl.execute('SELECT id FROM source_roots').fetchone()[0]
    s = src(ctl)
    r = admin.post(f'/admin/sources/{SID}', data={'csrf': token, 'name': s['name'], 'owner': s['owner'] or '', 'priority': '100', 'active': '1',
                                                  'location_kind': 'NETWORK', 'root_id': str(rid), 'relative': '..\\x.xlsx'})
    assert r.status_code == 400 and 'PATH_REJECTED' not in r.text and 'zatwierdzonym folderze' in r.text
    r = admin.post(f'/admin/sources/{SID}', data={'csrf': token, 'name': s['name'], 'owner': s['owner'] or '', 'priority': '100', 'active': '1',
                                                  'location_kind': 'NETWORK', 'root_id': str(rid), 'relative': 'lista-io.xlsx', 'refresh_minutes': '30'})
    assert r.status_code == 200 and 'NETWORK · Udział' in r.text and 'co 30 min' in r.text
    r = admin.post(f'/admin/sources/{SID}/refresh', data={'csrf': token})
    assert 'UNCHANGED' in r.text and source_io.status(ctl, SID)['outcome'] == 'UNCHANGED'


def test_adapters_are_read_only_and_use_fixed_endpoints():
    root = Path(source_io.__file__).parent
    for name in ('source_io.py', 'graph.py'):
        text = (root / name).read_text(encoding='utf-8')
        assert not re.search(r"write_bytes|write_text|\.unlink\(|rmtree|os\.remove|'w[b+]?'|\"w[b+]?\"", text), name
        assert not re.search(r"'(PUT|PATCH|DELETE)'", text), name
        tree = ast.parse(text)
        imported = {a.name.split('.')[0] for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
        assert not imported & {'subprocess', 'socket', 'smtplib', 'requests'}, name
    assert graph.GRAPH == 'https://graph.microsoft.com/v1.0' and graph.LOGIN == 'https://login.microsoftonline.com'
