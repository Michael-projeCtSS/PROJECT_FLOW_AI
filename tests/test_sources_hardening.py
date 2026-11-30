"""Sprint 08 continuation / ETAP A2 (L05–L07, L09): streamed Graph downloads with hard byte and time limits, separate
access states (credentials, site, library, source), Retry-After (seconds and HTTP date) with a persistent
next_retry_at on the real clock, Graph secret rotation, and the primary Tasks workbook read from an approved network
folder or SharePoint without a second import engine, without losing history and without duplicate events."""
import shutil
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from pathlib import Path

import httpx
import openpyxl
import pytest

from test_approvals import NOW, dbs, user  # noqa: F401
from test_live_sources import CLIENT, DRIVE, SECRET, SID, TENANT, Graph, as_network, as_sharepoint, hermetic, local_file, refresh, src, ws  # noqa: F401
from project_flow import connect, control, graph, retry, source_io, store

REAL = datetime(2027, 3, 15, 10, 0, tzinfo=timezone.utc)


@pytest.fixture(autouse=True)
def real_clock(monkeypatch):
    monkeypatch.setattr(source_io, 'real_clock', lambda: REAL)


# --- L05: streamed download -----------------------------------------------------------------------------------------

class Endless:
    """A download host that keeps sending 1 MB chunks (no Content-Length) — counts what was actually produced."""

    def __init__(self):
        self.produced = 0

    def __iter__(self):
        while True:
            self.produced += 1
            yield b'\0' * 1_000_000


def test_large_body_despite_small_declared_size_is_cut_off(ws, monkeypatch):
    mock = Graph(local_file(ws).read_bytes())
    as_sharepoint(ws, monkeypatch, mock)
    endless = Endless()
    original = mock.__call__

    def handler(request):
        if 'sharepoint.com' in str(request.url):
            mock.seen.append(request)
            return httpx.Response(200, content=endless)
        return original(request)
    monkeypatch.setattr(graph, 'transport_for', lambda: httpx.MockTransport(handler))
    r = refresh(ws)
    assert (r['outcome'], r['error_code']) == ('FAILED', 'SOURCE_TOO_LARGE')
    assert endless.produced <= connect.MAX_FILE // 1_000_000 + 2  # the download stopped right after the limit


def test_content_length_redirect_chain_and_time_limit(ws, monkeypatch):
    raw = local_file(ws).read_bytes()
    mock = Graph(raw)
    as_sharepoint(ws, monkeypatch, mock)
    original = mock.__call__

    def declared_huge(request):
        if 'sharepoint.com' in str(request.url):
            return httpx.Response(200, headers={'content-length': str(50 * 1024 * 1024)}, content=b'x')
        return original(request)
    monkeypatch.setattr(graph, 'transport_for', lambda: httpx.MockTransport(declared_huge))
    assert refresh(ws)['error_code'] == 'SOURCE_TOO_LARGE'

    def second_redirect(request):
        if 'sharepoint.com' in str(request.url):
            return httpx.Response(302, headers={'location': 'https://contoso.sharepoint.com/other'})
        return original(request)
    monkeypatch.setattr(graph, 'transport_for', lambda: httpx.MockTransport(second_redirect))
    assert refresh(ws)['error_code'] == 'DOWNLOAD_REJECTED'
    ticks = iter(range(0, 10_000, 100))  # every monotonic reading jumps 100 s
    monkeypatch.setattr(graph, 'monotonic', lambda: next(ticks))
    monkeypatch.setattr(graph, 'transport_for', lambda: httpx.MockTransport(original))
    assert refresh(ws)['error_code'] == 'NETWORK_UNAVAILABLE'


# --- L06: access states ---------------------------------------------------------------------------------------------

def test_token_is_not_proof_of_access_to_a_source(ws, monkeypatch):
    mock = Graph(local_file(ws).read_bytes())
    state = as_sharepoint(ws, monkeypatch, mock)
    assert state['code'] == 'CREDENTIALS_OK' and state['state'] == 'poświadczenia poprawne'
    ctl, _ = dbs(ws)
    assert source_io.access(ctl, src(ctl))['level'] == 'UNVERIFIED'
    result = source_io.verify_access(ctl, user(ctl, 'admin'), SID, NOW)
    assert result['level'] == 'SOURCE' and result['checked'] == ['SITE', 'LIBRARY', 'SOURCE']
    mock.faults = {'site': 403}
    result = source_io.verify_access(ctl, user(ctl, 'admin'), SID, NOW)
    assert result['level'] == 'DENIED' and result['failed_at'] == 'SITE'
    mock.faults = {'library': 403}
    assert source_io.verify_access(ctl, user(ctl, 'admin'), SID, NOW)['failed_at'] == 'LIBRARY'
    mock.faults = {'status': 403}
    assert source_io.verify_access(ctl, user(ctl, 'admin'), SID, NOW)['failed_at'] == 'SOURCE'
    mock.faults = {}
    source_io.verify_access(ctl, user(ctl, 'admin'), SID, NOW)
    s = src(ctl)
    connect.update_source(ctl, user(ctl, 'admin'), Path(ws['root']), SID, {
        'name': s['name'], 'owner': s['owner'] or '', 'priority': '100', 'active': '1', 'location_kind': 'SHAREPOINT', 'drive_id': DRIVE,
        'item_path': 'Projekty/DEMO-D/inna-lista.xlsx'})
    assert source_io.access(ctl, src(ctl))['level'] == 'UNVERIFIED'  # another file: the old verification does not apply


# --- L07: Retry-After -------------------------------------------------------------------------------------------------

def test_retry_after_seconds_and_http_date():
    assert retry.retry_after_seconds('120', REAL) == 120
    assert retry.retry_after_seconds(format_datetime(REAL + timedelta(minutes=5), usegmt=True), REAL) == 300
    assert retry.retry_after_seconds(format_datetime(REAL - timedelta(minutes=5), usegmt=True), REAL) == 0
    assert retry.retry_after_seconds('soon', REAL) is None and retry.retry_after_seconds(None, REAL) is None


def test_throttled_source_waits_for_retry_after_on_the_real_clock(ws, monkeypatch):
    mock = Graph(local_file(ws).read_bytes())
    as_sharepoint(ws, monkeypatch, mock)
    ctl, _ = dbs(ws)
    mock.faults = {'status': 429, 'retry_after': format_datetime(REAL + timedelta(minutes=10), usegmt=True)}
    assert refresh(ws)['outcome'] == 'DEFERRED'
    st = source_io.status(ctl, SID)
    assert st['next_retry_at'] == '2027-03-15T10:10:00Z'
    assert not source_io.due(ctl, src(ctl), NOW + timedelta(days=30))  # the business clock does not matter
    monkeypatch.setattr(source_io, 'real_clock', lambda: REAL + timedelta(minutes=9))
    assert not source_io.due(ctl, src(ctl), NOW)
    monkeypatch.setattr(source_io, 'real_clock', lambda: REAL + timedelta(minutes=10))
    assert source_io.due(ctl, src(ctl), NOW)
    mock.faults = {'status': 429, 'retry_after': '7200'}  # longer than the deferral window: a failure now
    r = refresh(ws)
    assert (r['outcome'], r['error_code']) == ('FAILED', 'SOURCE_THROTTLED')


def test_graph_secret_rotation_requires_a_new_test(ws, monkeypatch):
    mock = Graph(local_file(ws).read_bytes())
    as_sharepoint(ws, monkeypatch, mock)
    ctl, _ = dbs(ws)
    assert source_io.graph_state(ctl)['code'] == 'CREDENTIALS_OK'
    monkeypatch.setenv('PROJECT_FLOW_AI_GRAPH_CLIENT_SECRET', SECRET + '-rotated')
    assert source_io.graph_state(ctl)['code'] == 'READY_TO_TEST'
    assert SECRET not in '\n'.join(ctl.iterdump())


# --- L09: primary Tasks workbook from a network folder or SharePoint -------------------------------------------------

PRIMARY = 'DEMO-D:tasks'


def primary(ctl):
    return connect.source(ctl, PRIMARY)


def move_primary(ws, tmp_path, kind='NETWORK'):
    ctl, _ = dbs(ws)
    share = tmp_path / 'share' / 'Projekty'
    share.mkdir(parents=True, exist_ok=True)
    shutil.copy(Path(ws['root']) / primary(ctl)['path'], share / 'harmonogram.xlsx')
    rid = source_io.add_root(ctl, user(ctl, 'admin'), Path(ws['root']), 'Udział', str(tmp_path / 'share'), NOW)
    p = primary(ctl)
    connect.update_source(ctl, user(ctl, 'admin'), Path(ws['root']), PRIMARY, {
        'name': p['name'], 'owner': p['owner'] or '', 'priority': str(p['priority']), 'active': '1', 'location_kind': kind,
        'root_id': str(rid), 'relative': 'Projekty/harmonogram.xlsx'})
    return share / 'harmonogram.xlsx'


def refresh_primary(ws, now=NOW):
    ctl, data = dbs(ws)
    entry = next(e for e in control.registry(ctl) if e['project_id'] == 'DEMO-D')
    return source_io.refresh_primary(ctl, data, Path(ws['root']), primary(ctl), now.date(), now, entry)


def test_primary_workbook_from_a_network_folder_keeps_identity_and_history(ws, tmp_path):
    ctl, data = dbs(ws)
    identity = primary(ctl)['path']
    before = {t: data.execute(f'SELECT count(*) FROM {t} WHERE project_id = ?', ('DEMO-D',)).fetchone()[0]
              for t in ('snapshots', 'change_events', 'source_checks')}
    path = move_primary(ws, tmp_path)
    assert primary(ctl)['path'] == identity  # the identity (registry path) is unchanged
    r = refresh_primary(ws)
    assert r['outcome'] == 'UNCHANGED' and r['source_id'] == identity
    after = {t: data.execute(f'SELECT count(*) FROM {t} WHERE project_id = ?', ('DEMO-D',)).fetchone()[0] for t in before}
    assert after['snapshots'] == before['snapshots'] and after['change_events'] == before['change_events']  # no duplicates
    wb = openpyxl.load_workbook(path)
    ws_tasks = wb['Tasks']
    header = [c.value for c in ws_tasks[1]]
    ws_tasks.cell(row=2, column=header.index('status') + 1).value = 'DONE'
    wb.save(path)
    r = refresh_primary(ws, NOW + timedelta(minutes=5))
    assert r['outcome'] in ('NEW', 'REACTIVATED') and r['source_id'] == identity
    assert data.execute('SELECT count(*) FROM change_events WHERE project_id = ?', ('DEMO-D',)).fetchone()[0] > after['change_events']
    path.unlink()
    r = refresh_primary(ws, NOW + timedelta(minutes=10))
    assert (r['outcome'], r['error_code']) == ('FAILED', 'SOURCE_UNAVAILABLE')
    assert data.execute('SELECT source_id, outcome FROM source_checks WHERE project_id = ? ORDER BY id DESC', ('DEMO-D',)).fetchone() \
        == (identity, 'FAILED')
    entry = next(e for e in control.registry(ctl) if e['project_id'] == 'DEMO-D')
    assert connect.project_state(data, entry, store.utc_stamp(NOW + timedelta(minutes=11)))['status'] != 'FULL'


def test_primary_workbook_from_sharepoint_and_contract_errors(ws, monkeypatch):
    ctl, data = dbs(ws)
    raw = (Path(ws['root']) / primary(ctl)['path']).read_bytes()
    mock = Graph(raw)
    as_sharepoint(ws, monkeypatch, mock)
    p = primary(ctl)
    connect.update_source(ctl, user(ctl, 'admin'), Path(ws['root']), PRIMARY, {
        'name': p['name'], 'owner': p['owner'] or '', 'priority': str(p['priority']), 'active': '1', 'location_kind': 'SHAREPOINT',
        'drive_id': DRIVE, 'item_path': 'Projekty/DEMO-D/harmonogram.xlsx'})
    assert refresh_primary(ws)['outcome'] == 'UNCHANGED'
    wb = openpyxl.load_workbook(Path(ws['root']) / p['path'])
    wb['Tasks'].title = 'Zadania'
    import io
    buffer = io.BytesIO()
    wb.save(buffer)
    mock.raw = buffer.getvalue()
    r = refresh_primary(ws, NOW + timedelta(minutes=1))
    assert (r['outcome'], r['error_code']) == ('FAILED', 'MISSING_SHEET')  # the P00/P02 sheet contract still applies


def test_primary_identity_cannot_be_changed_through_the_source_form(ws):
    ctl, _ = dbs(ws)
    p = primary(ctl)
    connect.update_source(ctl, user(ctl, 'admin'), Path(ws['root']), PRIMARY, {
        'name': p['name'], 'owner': p['owner'] or '', 'priority': str(p['priority']), 'active': '1', 'location_kind': 'LOCAL',
        'path': 'projects/DEMO-D/inny.xlsx'})
    assert primary(ctl)['path'] == p['path']  # the local path of the primary source is its registry identity


def test_access_verification_and_primary_location_in_the_ui(ws, monkeypatch, tmp_path):
    import re
    from test_web import login, make_client
    mock = Graph(local_file(ws).read_bytes())
    as_sharepoint(ws, monkeypatch, mock)
    admin = make_client(ws)
    login(admin, 'admin')
    page = admin.get(f'/admin/sources/{SID}').text
    token = re.search(r'name="csrf" value="([^"]+)"', page).group(1)
    assert re.search(r'id="access-level">([^<]+)<', page).group(1) == 'dostęp niezweryfikowany'
    assert admin.post(f'/admin/sources/{SID}/verify-access', data={'csrf': 'forged'}).status_code == 403
    page = admin.post(f'/admin/sources/{SID}/verify-access', data={'csrf': token}).text
    assert re.search(r'id="access-level">([^<]+)<', page).group(1) == 'dostęp do źródła zweryfikowany'
    page = admin.get(f'/admin/sources/{PRIMARY}').text
    assert 'Lokalizacja harmonogramu' in page and 'kontrakt arkusza Tasks' in page
    pm = make_client(ws)
    login(pm, 'kierownik')
    assert pm.post(f'/admin/sources/{SID}/verify-access', data={'csrf': token}).status_code == 403
