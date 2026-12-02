"""Sprint 09 / ETAP E: Excel Connect simple mode — a deterministic proposal (sheet, header row, mapping with confidence)
that is never applied without confirmation, then the SAME preview + commit bound to the file and mapping hash.

- the proposal reproduces the hand-made UAT mappings of all six additional workbooks (PL headers, title rows);
- English headers (TAG, Device, Description, Status, Due Date, ETA, Revision, Quantity, Owner) are recognised;
- ambiguous headers and two columns claiming one field get no default (manual choice);
- HTTP: no import without the confirmation, only fields from the list, data operator only (PF-002), the workbook is
  never modified, the import lands as mapping v1 through the regular step 10.
"""
import hashlib
import re

import pytest

from project_flow import connect, demo_d, uat_project
from test_uat import OPERATOR, PID, csrf, plant  # noqa: F401


@pytest.mark.parametrize('key', sorted(uat_project.WORKBOOKS))
def test_proposal_reproduces_the_hand_made_mapping(key):
    spec = uat_project.WORKBOOKS[key]
    p = connect.propose(uat_project.workbook_bytes(spec), spec['type'])
    cfg = spec['config']
    assert (p['sheet'], p['header_row'], p['key']) == (cfg['sheet'], cfg['header_row'], cfg['key'])
    proposed = {c['header']: c['field'] for c in p['columns']}
    assert proposed == {h: s['field'] for h, s in cfg['columns'].items()}, [(c['header'], c['level'], c['options']) for c in p['columns']]
    assert all(c['level'] in ('EXACT', 'PARTIAL') for c in p['columns'])


def workbook(sheet, headers, rows, title=None):
    return demo_d.workbook_bytes({'sheet': sheet, 'headers': headers, 'rows': rows, **({'title': title} if title else {})})


def test_english_headers_and_confidence_levels():
    eq = connect.propose(workbook('Devices', ['TAG', 'Device name', 'Description', 'Status', 'Owner'], [['M-1', 'Motor', 'Pump motor', 'ok', 'EL']]),
                         'Equipment')
    assert {c['header']: c['field'] for c in eq['columns']} == {'TAG': 'tag', 'Device name': 'name', 'Description': 'description',
                                                                 'Status': 'status', 'Owner': 'owner'}
    mat = connect.propose(workbook('BOM', ['Item no', 'Description', 'Quantity', 'ETA', 'Status'], [['1', 'VFD', '2', '2026-12-01', 'zamówiony']],
                                   title=['Bill of materials']), 'Materials')
    assert mat['header_row'] == 2 and mat['key'] == 'material_id' and {c['field'] for c in mat['columns']} >= {'material_id', 'quantity', 'eta'}
    assert mat['status_map'] == {'zamówiony': 'ORDERED'}  # PL status words normalised, shown to the user before confirming
    doc = connect.propose(workbook('Docs', ['Document no', 'Title', 'Revision', 'Status', 'Due Date'], [['E-1', 'Schemat', 'A', 'DRAFT', '']]),
                          'Documents')
    assert {c['header']: c['field'] for c in doc['columns']}['Revision'] == 'revision'


def test_ambiguity_is_never_resolved_silently():
    p = connect.propose(workbook('X', ['Tag', 'Oznaczenie', 'Kolor obudowy'], [['A', 'B', 'szary']]), 'Equipment')
    levels = {c['header']: (c['level'], c['field']) for c in p['columns']}
    assert levels['Tag'] == ('AMBIGUOUS', '') and levels['Oznaczenie'] == ('AMBIGUOUS', '')  # two columns claim the device tag
    assert levels['Kolor obudowy'] == ('NONE', '')


def add_source(plant, name, path, stype='IO List'):
    r = plant['admin'].post('/admin/sources', {'project_id': PID, 'type': stype, 'name': name, 'owner': 'Automatyka', 'path': path,
                                               'priority': '50', 'location_kind': 'LOCAL', 'refresh_minutes': '0'},
                            page_url=f'/admin/sources?project={PID}', follow_redirects=False)
    assert r.status_code == 303
    return r.headers['location'].rsplit('/', 1)[1].replace('%3A', ':')


def test_simple_mode_over_http_confirm_preview_commit(plant):
    sid = add_source(plant, 'Lista I/O (EN)', f'projects/{PID}/io-en.xlsx')
    raw = workbook('Signals', ['Signal tag', 'Device', 'Signal type', 'Cabinet', 'Channel', 'Drawing'],
                   [['DI-9001', 'M-1101', 'DI', 'S10', 7, 'E-101'], ['AI-9002', 'PT-1201', 'AI', 'S11', 8, 'K-101']], title=['Line L3 signals'])
    path = plant['lay'].root / 'projects' / PID / 'io-en.xlsx'
    path.write_bytes(raw)
    before = hashlib.sha256(path.read_bytes()).hexdigest()
    op = plant['operator']
    url = f'/admin/sources/{sid}/import'
    token = csrf(op.get(url).text)
    page = op.c.post(f'{url}/upload', data={'csrf': token, 'mode': 'simple'}, files={'file': ('io.xlsx', raw, 'application/octet-stream')})
    assert page.status_code == 200 and 'Tryb prosty' in page.text and 'pewne — znany nagłówek' in page.text
    assert 'arkusz „Signals” · wiersz nagłówków 2' in page.text
    fields = dict(re.findall(r'name="(field__\d+)".*?<option value="([^"]+)" selected', page.text, re.S))
    sha = re.search(r'name="sha" value="([^"]+)"', page.text).group(1)
    form = {'csrf': token, 'step': '20', 'sha': sha, 'config': '{}', 'key': 'io_tag', 'action': 'next', **fields}
    refused = op.c.post(url, data=form)
    assert refused.status_code == 400 and 'Potwierdź' in refused.text  # no import without the confirmation
    bad = op.c.post(url, data={**form, 'confirm': '1', 'field__0': 'password_hash'})
    assert bad.status_code == 400 and 'Wybierz pole z listy' in bad.text
    assert plant['admin'].c.post(url, data={**form, 'csrf': csrf(plant['admin'].get('/admin').text), 'confirm': '1'}).status_code in (400, 403)
    preview = op.c.post(url, data={**form, 'confirm': '1'})
    assert preview.status_code == 200 and 'Krok 9 z 10' in preview.text and '<strong>2</strong> <span class="faint">poprawnych rekordów' in preview.text
    state = dict(re.findall(r'name="(sha|config)" value="([^"]*)"', preview.text))
    import html as h
    state = {k: h.unescape(v) for k, v in state.items()}
    step10 = op.c.post(url, data={'csrf': token, 'step': '9', 'action': 'next', **state})
    tok = re.search(r'name="token" value="([^"]+)"', step10.text).group(1)
    done = op.c.post(url, data={'csrf': token, 'step': '10', 'action': 'next', 'token': tok, **state})
    assert done.status_code == 200 and 'Zaimportowano' in done.text
    assert 'wersja v1 · arkusz „Signals”' in plant['admin'].get(f'/admin/sources/{sid}').text
    assert hashlib.sha256(path.read_bytes()).hexdigest() == before  # the workbook is only read
