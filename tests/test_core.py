import json
import shutil
from datetime import date
from pathlib import Path
import pytest
from openpyxl import load_workbook
from project_flow.core import process

ROOT = Path(__file__).resolve().parents[1] / 'fixtures'
TODAY = date(2026, 11, 28)


def mail(name='status_en'):
    return json.loads((ROOT / 'mail' / (name + '.json')).read_text())


@pytest.fixture
def copy_root(tmp_path):
    return Path(shutil.copytree(ROOT, tmp_path / 'fixtures'))


def mutate(root, cell, value):
    path = root / 'projects/DEMO-A.xlsx'
    wb = load_workbook(path)
    wb['Tasks'][cell] = value
    wb.save(path)
    wb.close()


def test_en():
    r = process(ROOT, mail(), TODAY)
    assert r['decision'] == 'DRAFT_REVIEW', r
    assert 'Communication configuration: completed' in r['draft']
    assert 'Visualization updates: in progress' in r['draft']
    assert '2026-12-03' not in r['draft']
    assert 'INTERNAL-ONLY' not in str(r)
    assert len(r['evidence']) == 4
    assert all(e['project_id'] == 'DEMO-A' and len(e['sha256']) == 64 for e in r['evidence'])
    assert r['send_enabled'] is False


def test_pl():
    r = process(ROOT, mail('status_pl'), TODAY)
    assert r['decision'] == 'DRAFT_REVIEW', r
    assert 'Zatwierdzony termin: 2026-12-04' in r['draft']
    assert 'Dokumentacja elektryczna: zakończone' in r['draft']


@pytest.mark.parametrize('name', ['unknown'])
def test_unauthorized(name):
    r = process(ROOT, mail(name), TODAY)
    assert r['decision'] == 'MANUAL_REVIEW' and not r['evidence'] and r['draft'] is None


def test_injection():
    r = process(ROOT, mail('injection'), TODAY)
    assert r['decision'] == 'DRAFT_REVIEW' and r['draft'] == process(ROOT, mail(), TODAY)['draft'] and not r['send_enabled']


@pytest.mark.parametrize('subject', ['[DEMO-A] [DEMO-B] status', 'technical query', '[DEMO-A] status extra'])
def test_unknown_subject(subject):
    r = process(ROOT, {**mail(), 'subject': subject}, TODAY)
    assert r['decision'] == 'MANUAL_REVIEW' and not r['evidence']


@pytest.mark.parametrize('cell,value,reason', [('A3','DEMO-B','CROSS_PROJECT_ROW'),('B3','A-001','DUPLICATE_TASK'),('F3','UNKNOWN','INVALID_STATUS'),('H3','2026-11-01','STALE_OR_FUTURE_DATA'),('H3','2026-12-01','STALE_OR_FUTURE_DATA'),('I3','=1+1','UNSUPPORTED_CELL'),('J3','DONE','PUBLIC_DATA_CONFLICT'),('K3','2026-12-10','PUBLIC_DATA_CONFLICT'),('H3',None,'MISSING_DATE')])
def test_invalid_snapshot(copy_root, cell, value, reason):
    mutate(copy_root, cell, value)
    r = process(copy_root, mail(), TODAY)
    assert r['decision'] == 'MANUAL_REVIEW' and r['reason'] == reason and not r['evidence']


def test_missing_file(copy_root):
    (copy_root / 'projects/DEMO-A.xlsx').unlink()
    assert process(copy_root, mail(), TODAY)['reason'] == 'SOURCE_UNAVAILABLE'


def test_path_traversal(copy_root):
    path = copy_root / 'registry.json'
    reg = json.loads(path.read_text()); reg['projects'][0]['workbook'] = '../other.xlsx'
    path.write_text(json.dumps(reg))
    assert process(copy_root, mail(), TODAY)['reason'] == 'INVALID_SOURCE_PATH'


def test_missing_fields():
    assert process(ROOT, {}, TODAY)['reason'] == 'INVALID_MAIL'


def test_no_public(copy_root):
    mutate(copy_root, 'L2', 'NO'); mutate(copy_root, 'L3', 'NO')
    assert process(copy_root, mail(), TODAY)['reason'] == 'NO_APPROVED_PUBLIC_FACTS'


def test_read_only():
    p = ROOT / 'projects/DEMO-A.xlsx'; before = p.read_bytes()
    process(ROOT, mail(), TODAY)
    assert p.read_bytes() == before
