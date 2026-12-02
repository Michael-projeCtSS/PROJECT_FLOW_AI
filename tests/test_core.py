import json
import shutil
import zipfile
from datetime import date
from pathlib import Path
import pytest
from openpyxl import load_workbook
from project_flow.core import MAX_FILE, MAX_UNPACKED, process

ROOT = Path(__file__).resolve().parents[1] / 'fixtures'
TODAY = date(2026, 11, 28)


def mail(name='status_en'):
    return json.loads((ROOT / 'mail' / (name + '.json')).read_text(encoding='utf-8'))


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


@pytest.mark.parametrize('cell,value,reason', [('A3','DEMO-B','CROSS_PROJECT_ROW'),('B3','A-001','DUPLICATE_TASK'),('F3','UNKNOWN','INVALID_STATUS'),('H3','2026-11-01','STALE_OR_FUTURE_DATA'),('H3','2026-12-01','STALE_OR_FUTURE_DATA'),('I3','=1+1','UNSUPPORTED_CELL'),('J3','DONE','PUBLIC_DATA_CONFLICT'),('K3','2026-12-10','PUBLIC_DATA_CONFLICT'),('H3',None,'MISSING_DATE'),
    ('H3','27.11.2026','INVALID_DATE'),('C3',None,'INVALID_ROW'),('M1','extra','SCHEMA_MISMATCH'),('A1','Project_ID','SCHEMA_MISMATCH'),
    ('I3',None,'INVALID_PUBLIC_SUMMARY'),('I3','x' * 301,'INVALID_PUBLIC_SUMMARY'),('J3',None,'MISSING_PUBLIC_STATUS')])
def test_invalid_snapshot(copy_root, cell, value, reason):
    mutate(copy_root, cell, value)
    r = process(copy_root, mail(), TODAY)
    assert r['decision'] == 'MANUAL_REVIEW' and r['reason'] == reason and not r['evidence']


def edit_workbook(root, change):
    path = root / 'projects/DEMO-A.xlsx'
    wb = load_workbook(path)
    change(wb)
    wb.save(path)
    wb.close()


@pytest.mark.parametrize('change,reason', [
    (lambda wb: setattr(wb['Tasks'], 'title', 'Other'), 'MISSING_SHEET'),
    (lambda wb: wb['Tasks'].delete_rows(2, 3), 'EMPTY_SNAPSHOT'),
])
def test_invalid_workbook_structure(copy_root, change, reason):
    edit_workbook(copy_root, change)
    r = process(copy_root, mail(), TODAY)
    assert r['decision'] == 'MANUAL_REVIEW' and r['reason'] == reason and not r['evidence']


def add_part(root, name, data, compression=zipfile.ZIP_DEFLATED):
    with zipfile.ZipFile(root / 'projects/DEMO-A.xlsx', 'a', compression=compression) as archive:
        archive.writestr(name, data)


@pytest.mark.parametrize('name,data,reason', [
    ('xl/vbaProject.bin', b'x', 'ACTIVE_CONTENT'),
    ('xl/macrosheets/sheet1.xml', b'<x/>', 'ACTIVE_CONTENT'),
    ('xl/activeX/activeX1.xml', b'<x/>', 'ACTIVE_CONTENT'),
    ('xl/embeddings/oleObject1.bin', b'x', 'ACTIVE_CONTENT'),
    ('xl/externalLinks/externalLink1.xml', b'<x/>', 'EXTERNAL_DATA'),
    ('xl/ExternalLinks/externalLink1.xml', b'<x/>', 'EXTERNAL_DATA'),
    ('xl/connections.xml', b'<x/>', 'EXTERNAL_DATA'),
    ('XL/Connections.xml', b'<x/>', 'EXTERNAL_DATA'),
    ('xl/queryTables/queryTable1.xml', b'<x/>', 'EXTERNAL_DATA'),
    ('xl/model/item.data', b'x', 'EXTERNAL_DATA'),
    ('customXml/item9.xml', b'<DataMashup xmlns="http://schemas.microsoft.com/DataMashup">AAA=</DataMashup>', 'EXTERNAL_DATA'),
])
def test_active_or_external_content_rejected(copy_root, name, data, reason):
    add_part(copy_root, name, data)
    r = process(copy_root, mail(), TODAY)
    assert r['decision'] == 'MANUAL_REVIEW' and r['reason'] == reason and not r['evidence']


def test_harmless_custom_xml_allowed(copy_root):
    add_part(copy_root, 'customXml/item9.xml', b'<metadata/>')
    assert process(copy_root, mail(), TODAY)['decision'] == 'DRAFT_REVIEW'


@pytest.mark.parametrize('size,compression', [(MAX_FILE + 1, zipfile.ZIP_STORED), (MAX_UNPACKED + 1, zipfile.ZIP_DEFLATED)])
def test_size_limits(copy_root, size, compression):
    data = bytes(range(256)) * (size // 256 + 1) if compression == zipfile.ZIP_STORED else b'\0' * size
    add_part(copy_root, 'pad.bin', data, compression)
    assert process(copy_root, mail(), TODAY)['reason'] == 'SOURCE_TOO_LARGE'


def test_missing_file(copy_root):
    (copy_root / 'projects/DEMO-A.xlsx').unlink()
    assert process(copy_root, mail(), TODAY)['reason'] == 'SOURCE_UNAVAILABLE'


def test_path_traversal(copy_root):
    path = copy_root / 'registry.json'
    reg = json.loads(path.read_text(encoding='utf-8')); reg['projects'][0]['workbook'] = '../other.xlsx'
    path.write_text(json.dumps(reg), encoding='utf-8')
    assert process(copy_root, mail(), TODAY)['reason'] == 'INVALID_SOURCE_PATH'


def test_malformed_registry(copy_root):
    (copy_root / 'registry.json').write_text('{not json', encoding='utf-8')
    r = process(copy_root, mail(), TODAY)
    assert r['decision'] == 'MANUAL_REVIEW' and r['reason'] == 'INPUT_OR_SOURCE_ERROR' and not r['evidence']


@pytest.mark.parametrize('changes,reason', [
    ({'subject': '[DEMO-Z] status'}, 'UNAUTHORIZED_OR_UNKNOWN_PROJECT'),
    ({'subject': '[demo-a] status'}, 'UNSUPPORTED_OR_AMBIGUOUS_SUBJECT'),
    ({'sender': 'Customer A <customer-a@example.com>'}, 'UNAUTHORIZED_OR_UNKNOWN_PROJECT'),
    ({'language': 'de'}, 'UNSUPPORTED_LANGUAGE'),
])
def test_mail_rejections(changes, reason):
    r = process(ROOT, {**mail(), **changes}, TODAY)
    assert r['decision'] == 'MANUAL_REVIEW' and r['reason'] == reason and not r['evidence']


def test_status_keyword_case_insensitive():
    assert process(ROOT, {**mail(), 'subject': '[DEMO-A] STATUS'}, TODAY)['decision'] == 'DRAFT_REVIEW'


def test_missing_fields():
    assert process(ROOT, {}, TODAY)['reason'] == 'INVALID_MAIL'


def test_no_public(copy_root):
    mutate(copy_root, 'L2', 'NO'); mutate(copy_root, 'L3', 'NO')
    assert process(copy_root, mail(), TODAY)['reason'] == 'NO_APPROVED_PUBLIC_FACTS'


def test_read_only():
    p = ROOT / 'projects/DEMO-A.xlsx'; before = p.read_bytes()
    process(ROOT, mail(), TODAY)
    assert p.read_bytes() == before


def rewrite_part(root, name, transform):
    path = root / 'projects/DEMO-A.xlsx'
    with zipfile.ZipFile(path) as src:
        items = [(i.filename, src.read(i)) for i in src.infolist()]
    with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as dst:
        for filename, data in items:
            dst.writestr(filename, transform(data) if filename == name else data)


CT, RELS = '[Content_Types].xml', 'xl/worksheets/_rels/sheet1.xml.rels'
MAIN = b'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml'


def rel(type_, target='file:///C:/x.xlsx'):
    return lambda d: d.replace(b'</Relationships>', b'<Relationship Id="rX9" Type="' + type_ + b'" Target="'
                               + target.encode() + b'" TargetMode="External"/></Relationships>')


@pytest.mark.parametrize('name,transform,extra,reason', [
    (CT, lambda d: d.replace(b'</Types>', b'<Override PartName="/xl/custom.bin" ContentType="application/vnd.ms-office.vbaProject"/></Types>'),
     ('xl/custom.bin', b'x'), 'ACTIVE_CONTENT'),
    (CT, lambda d: d.replace(MAIN, b'application/vnd.ms-excel.sheet.macroEnabled.main+xml'), None, 'ACTIVE_CONTENT'),
    (CT, lambda d: d.replace(MAIN, b'application/vnd.openxmlformats-officedocument.spreadsheetml.template.main+xml'), None, 'INVALID_PACKAGE'),
    (CT, lambda d: d.replace(b'</Types>', b'<Override PartName="/xl/x.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.connections+xml"/></Types>'),
     None, 'EXTERNAL_DATA'),
    (RELS, rel(b'http://example.com/custom'), None, 'EXTERNAL_DATA'),
    (RELS, rel(b'http://schemas.openxmlformats.org/officeDocument/2006/relationships/oleObject'), None, 'ACTIVE_CONTENT'),
    (RELS, lambda d: d.replace(b'?>', b'?><!DOCTYPE Relationships>', 1), None, 'INVALID_PACKAGE'),
    (RELS, lambda d: b'<not-xml', None, 'INVALID_PACKAGE'),
])
def test_package_metadata_rejected_regardless_of_part_names(copy_root, name, transform, extra, reason):
    rewrite_part(copy_root, name, transform)
    if extra:
        add_part(copy_root, *extra)
    r = process(copy_root, mail(), TODAY)
    assert r['decision'] == 'MANUAL_REVIEW' and r['reason'] == reason and not r['evidence']


def test_external_hyperlink_relationship_allowed(copy_root):
    rewrite_part(copy_root, RELS, rel(b'http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink',
                                      'https://example.com/doc'))
    assert process(copy_root, mail(), TODAY)['decision'] == 'DRAFT_REVIEW'


@pytest.mark.parametrize('name', ['../evil.xml', 'xl/WORKSHEETS/sheet1.xml', 'xl//double.xml', 'xl/a:b.xml'])
def test_unusual_or_ambiguous_part_names_rejected(copy_root, name):
    add_part(copy_root, name, b'<x/>')
    assert process(copy_root, mail(), TODAY)['reason'] == 'INVALID_PACKAGE'
