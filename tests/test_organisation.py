"""Sprint 10 / ETAP F, G, H, J on the 7-role plant ZK-L3 (HTTP + module level):

- pilot policies: emergency access 8 h by default, 24 h at most, earlier 72 h grants kept and marked, review after the
  fact (never by the user of the grant), shared-field policy not widenable from the settings;
- organisation settings: closed set of keys, validation, audit, real effects (working days in reminders, freshness
  default in the registry), PNG-only logo, backup policy in config.json;
- dictionaries: versions, conflicts with built-ins (explicit override), impact preview with counts only, activation,
  restore, FAT/SAT classification naming the version, Connect proposals with company headers and department aliases
  applied only through the confirmed mapping;
- diagnostics: center for administrators only, package without secrets, message contents, workbook cells, usernames,
  project names or full paths.
"""
import copy
import io
import json
import re
import struct
import zipfile
import zlib
from datetime import date, datetime, timedelta, timezone

import pytest

from project_flow import connect, control, demo_d, dictionaries, mailcenter, model, org_settings, uat_project
from project_flow.web import auth
from test_uat import PID, csrf, plant  # noqa: F401


def ctl(plant):
    return auth.connect(plant['lay'].auth_db)


def admin_user(conn, name='admin'):
    row = conn.execute('SELECT id, username, system_role FROM users WHERE username = ?', (name,)).fetchone()
    return {'id': row[0], 'username': row[1], 'system_role': row[2]}


def audit_count(conn, action):
    return conn.execute('SELECT count(*) FROM audit_log WHERE action = ?', (action,)).fetchone()[0]


def png(width=8, height=8) -> bytes:
    raw = b''.join(b'\0' + b'\x42\x63\xeb\xff' * width for _ in range(height))
    chunk = lambda t, d: struct.pack('>I', len(d)) + t + d + struct.pack('>I', zlib.crc32(t + d) & 0xFFFFFFFF)  # noqa: E731
    return b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', width, height, 8, 6, 0, 0, 0)) + chunk(b'IDAT', zlib.compress(raw)) + chunk(b'IEND', b'')


# --- H: pilot policies ------------------------------------------------------------------------------------------------

def test_emergency_policy_limits_legacy_grants_and_review(plant):
    conn = ctl(plant)
    try:
        with pytest.raises(control.ControlError, match='od 1 do 24'):
            control.emergency_access(conn, 'uat-zakupy', PID, 'PROJECT_MANAGER', 'kierownik niedostępny — decyzja PO', hours=25)
        now = datetime.now(timezone.utc)
        expires = control.emergency_access(conn, 'uat-zakupy', PID, 'PROJECT_MANAGER', 'kierownik niedostępny — decyzja PO', now=now)
        assert expires == (now + timedelta(hours=8)).strftime('%Y-%m-%dT%H:%M:%SZ')  # 8 h by default
        uid = conn.execute("SELECT id FROM users WHERE username = 'uat-montaz'").fetchone()[0]
        start = now - timedelta(hours=1)
        conn.execute("INSERT INTO emergency_grants (user_id, project_id, role, previous_role, reason, granted_at, expires_at) VALUES (?, ?, 'COMMISSIONING', "
                     "'ASSEMBLY', 'nadanie sprzed Sprintu 10', ?, ?)", (uid, PID, start.strftime('%Y-%m-%dT%H:%M:%SZ'),
                                                                        (start + timedelta(hours=72)).strftime('%Y-%m-%dT%H:%M:%SZ')))
        legacy = next(g for g in control.emergency_grants(conn) if g['username'] == 'uat-montaz')
        assert legacy['legacy_policy'] and control.expire_emergency(conn, now) == 0  # kept: not shortened by the new policy
        conn.execute("UPDATE emergency_grants SET expires_at = '2000-01-01T00:00:00Z' WHERE ended_at IS NULL AND user_id = (SELECT id FROM users WHERE username = 'uat-zakupy')")
        assert control.expire_emergency(conn, now) == 1
        (ended,) = [g for g in control.grants_to_review(conn) if g['username'] == 'uat-zakupy']
        with pytest.raises(control.ControlError, match='co najmniej 10'):
            control.review_emergency(conn, admin_user(conn), ended['id'], 'ok')
        control.review_emergency(conn, admin_user(conn), ended['id'], 'Dostęp uzasadniony, użyty do zatwierdzenia dostawy.')
        assert not [g for g in control.grants_to_review(conn) if g['id'] == ended['id']] and audit_count(conn, 'EMERGENCY_ACCESS_REVIEWED') == 1
    finally:
        conn.close()
    page = plant['admin'].get('/admin/policies').text
    assert 'Pola współdzielone kart urządzeń' in page and 'wcześniejsza polityka' in page and 'IOPoint' in page or 'Punkt' in page


def test_shared_field_policy_cannot_be_widened_from_settings(plant):
    conn = ctl(plant)
    try:
        with pytest.raises(org_settings.SettingError, match='Nieznane'):
            org_settings.set_setting(conn, admin_user(conn), 'relation_fields', {'Equipment': ['serial']})
    finally:
        conn.close()


# --- F: organisation settings ------------------------------------------------------------------------------------------

def test_settings_are_validated_audited_and_take_effect(plant):
    admin = plant['admin']
    page = admin.get('/admin/settings').text
    assert 'Ustawienia organizacji' in page and 'Europe/Warsaw' in page
    assert admin.c.post('/admin/settings', data={'section': 'general'}).status_code == 403  # CSRF
    r = admin.post('/admin/settings', {'section': 'general', 'working_days': ['0', '1', '2', '3'], 'business_max_age_days': '7',
                                       'default_template': 'retrofit', 'default_status': 'ACTIVE'}, follow_redirects=True)
    assert 'Zapisano ustawienia' in r.text
    bad = admin.post('/admin/settings', {'section': 'general', 'working_days': [], 'business_max_age_days': '7', 'default_template': 'retrofit',
                                         'default_status': 'ACTIVE'}, follow_redirects=True)
    assert 'co najmniej jeden dzień' in bad.text
    conn = ctl(plant)
    try:
        assert org_settings.get(conn, 'working_days') == [0, 1, 2, 3] and audit_count(conn, 'ORG_SETTING_CHANGED') >= 4
        entry = next(e for e in control.registry(conn) if e['project_id'] == PID)
        assert entry['org_business_max_age'] == 7 and model.business_max_age(entry) == 7
        assert 'org_business_max_age' not in json.dumps(entry.get('workflow'))  # approval bindings depend on workflow only
    finally:
        conn.close()
    assert org_settings.working_days_until(date(2026, 12, 4), date(2026, 12, 7), [0, 1, 2, 3, 4]) == 1  # Friday -> Monday
    assert plant['users']['uat-kierownik'].get('/admin/settings').status_code == 403


def test_logo_png_only_served_to_signed_in_users(plant):
    admin = plant['admin']
    token = csrf(admin.get('/admin/settings').text)
    svg = admin.c.post('/admin/settings/logo', data={'csrf': token}, files={'file': ('logo.svg', b'<svg onload=alert(1)>', 'image/svg+xml')},
                       follow_redirects=True)
    assert 'wyłącznie plik PNG' in svg.text
    big = admin.c.post('/admin/settings/logo', data={'csrf': token}, files={'file': ('logo.png', png(2000, 10), 'image/png')}, follow_redirects=True)
    assert 'wymiary' in big.text
    ok = admin.c.post('/admin/settings/logo', data={'csrf': token}, files={'file': ('logo.png', png(), 'image/png')}, follow_redirects=True)
    assert 'Zapisano logo' in ok.text
    assert plant['users']['uat-automatyk'].get('/org/logo.png').content.startswith(b'\x89PNG')
    from fastapi.testclient import TestClient
    assert TestClient(plant['app'], base_url='http://127.0.0.1').get('/org/logo.png', follow_redirects=False).status_code == 303  # login first
    assert 'class="org-logo"' in plant['users']['uat-automatyk'].get(f'/p/{PID}/dashboard').text


def test_backup_policy_written_to_config_and_audited(plant):
    admin = plant['admin']
    r = admin.post('/admin/settings', {'section': 'backup', 'backup_keep': '12', 'auto_backup_hours': '12'}, follow_redirects=True)
    assert 'Zapisano ustawienia' in r.text
    cfg = json.loads(plant['lay'].config.read_text(encoding='utf-8'))
    assert cfg['backup_keep'] == 12 and cfg['auto_backup_hours'] == 12
    bad = admin.post('/admin/settings', {'section': 'backup', 'backup_keep': '0', 'auto_backup_hours': '12'}, follow_redirects=True)
    assert 'od 1 do 100' in bad.text
    conn = ctl(plant)
    try:
        assert audit_count(conn, 'BACKUP_POLICY_CHANGED') == 1
    finally:
        conn.close()


# --- G: dictionaries --------------------------------------------------------------------------------------------------

def test_dictionary_versions_conflicts_impact_activation_and_restore(plant):
    spec = copy.deepcopy(uat_project.WORKBOOKS['tests'])
    spec['rows'][1][4] = 'do poprawy'  # company wording, not recognised by the built-in vocabulary
    demo_d.write(plant['lay'].root, spec)
    plant['admin'].post(f'/admin/projects/{PID}/refresh', {}, page_url=f'/admin/sources?project={PID}')
    co = plant['users']['uat-rozruch']
    before = co.get(f'/p/{PID}/tests').text
    assert 'Wynik nierozpoznany' in before and 'Klasyfikacja wyników: wartości wbudowane' in before
    conn = ctl(plant)
    try:
        actor = admin_user(conn)
        v = dictionaries.new_draft(conn, actor)
        dictionaries.add_entry(conn, actor, v, 'test_results', 'do poprawy', 'FAILED')
        conflicts = dictionaries.add_entry(conn, actor, v, 'test_results', 'OK', 'FAILED')  # would change a built-in meaning
        assert conflicts and 'świadomego nadpisania' in conflicts[0]
        with pytest.raises(dictionaries.DictionaryError, match='sprzeczne'):
            dictionaries.activate(conn, actor, v)
        dictionaries.remove_entries(conn, actor, v, ['test_results|OK'])
        data_conn = __import__('project_flow.store', fromlist=['x']).connect(plant['lay'].data_db)
        try:
            effect = dictionaries.impact(conn, data_conn, dictionaries.get_version(conn, v)['content'], datetime.now(timezone.utc))
        finally:
            data_conn.close()
        assert effect['fat_sat'] == [{'project_id': PID, 'changes': {'Wynik nierozpoznany → Niezaliczony': 1}, 'total': 1}]
        assert 'do poprawy' not in json.dumps(effect, ensure_ascii=False) and 'T-FAT' not in json.dumps(effect)  # counts, no contents
        dictionaries.activate(conn, actor, v)
        assert dictionaries.active(conn)['version'] == v and audit_count(conn, 'DICTIONARY_ACTIVATED') == 1
        with pytest.raises(dictionaries.DictionaryError, match='roboczą'):
            dictionaries.add_entry(conn, actor, v, 'test_results', 'x y', 'PASSED')  # history is immutable
    finally:
        conn.close()
    after = co.get(f'/p/{PID}/tests').text
    assert 'Niezaliczony' in after and f'słownik organizacji v{v}' in after and 'w źródle: „do poprawy”' not in after
    page = plant['admin'].get('/admin/dictionaries').text
    assert f'v{v}' in page and 'ACTIVE' in page
    # restore the empty state as a new version (v+1 from nothing: a draft of the built-ins only)
    conn = ctl(plant)
    try:
        actor = admin_user(conn)
        r = dictionaries.new_draft(conn, actor, None)
        dictionaries.remove_entries(conn, actor, r, ['test_results|do poprawy'])
        dictionaries.activate(conn, actor, r)
        restored = dictionaries.new_draft(conn, actor, v, 'przywrócenie')
        assert dictionaries.get_version(conn, restored)['restored_from'] == v
        dictionaries.activate(conn, actor, restored)
        assert dictionaries.active(conn)['content']['test_results'] == {'do poprawy': 'FAILED'}
    finally:
        conn.close()
    assert plant['users']['uat-kierownik'].get('/admin/dictionaries').status_code == 403


def test_company_headers_and_department_aliases_only_through_the_confirmed_mapping(plant):
    raw = demo_d.workbook_bytes({'sheet': 'Aparatura', 'headers': ['Nr aparatu', 'Nazwa', 'Branża'], 'rows': [['PT-9', 'Przetwornik', 'EL']]})
    plain = connect.propose(raw, 'Equipment')
    assert {c['header']: c['field'] for c in plain['columns']}['Nr aparatu'] == ''
    conn = ctl(plant)
    try:
        actor = admin_user(conn)
        v = dictionaries.new_draft(conn, actor)
        dictionaries.add_entry(conn, actor, v, 'headers', 'Nr aparatu', 'tag', 'Equipment')
        dictionaries.add_entry(conn, actor, v, 'headers', 'Branża', 'department', 'Equipment')
        dictionaries.add_entry(conn, actor, v, 'departments', 'EL', 'Elektryka')
        org = dictionaries.get_version(conn, v)['content']
    finally:
        conn.close()
    proposal = connect.propose(raw, 'Equipment', dictionary=org)
    assert {c['header']: c['field'] for c in proposal['columns']}['Nr aparatu'] == 'tag' and proposal['department_map'] == {'EL': 'Elektryka'}
    config = connect.config_from_proposal(proposal, {c['header']: c['field'] for c in proposal['columns']}, 'tag')
    entities, errors = connect.parse(raw, connect.validate_config(config, 'Equipment'), 'AKPiA')
    assert not errors and entities[0][3]['department'] == 'Elektryka'


# --- J: diagnostics ---------------------------------------------------------------------------------------------------

def test_diagnostics_center_and_package_reveal_no_secrets_or_contents(plant):
    lay = plant['lay']
    secret = 'sk-ant-api03-' + 'Q' * 40
    with (lay.logs / 'projectflow.log').open('a', encoding='utf-8') as log:
        log.write(f'2026-12-01 ERROR api_key={secret} user jan.kowalski@firma.pl path C:\\Users\\jan\\Projekty\\{PID}\\tajne.xlsx '
                  f'url https://firma.sharepoint.com/sites/x token Bearer abcdefghijklmnopqrstuvwxyz123456\n')
    conn = ctl(plant)
    try:
        control.set_authorized_senders(conn, {'id': None, 'username': 'admin', 'system_role': 'ADMIN'}, PID, ['klient@example.com'])
        mailcenter.receive(conn, {'message_key': 'SYN-DIAG-1', 'sender': 'klient@example.com', 'subject': f'[{PID}] poufny temat', 'language': 'pl',
                                  'auth': 'mx.example.com; spf=pass smtp.mailfrom=example.com; dkim=pass header.d=example.com; dmarc=pass header.from=example.com',
                                  'body': 'Poufna treść wiadomości klienta 778899'}, datetime.now(timezone.utc))
    finally:
        conn.close()
    admin = plant['admin']
    center = admin.get('/admin/diagnostics').text
    assert 'Centrum diagnostyki' in center and 'tryb bezpieczeństwa' in center and 'wnioski o dostęp' in center
    assert plant['users']['uat-kierownik'].get('/admin/diagnostics').status_code == 403
    preview = admin.get('/admin/diagnostics/package').text
    assert 'Nie zawiera' in preview and secret not in preview
    r = admin.post('/admin/diagnostics/package', {}, page_url='/admin/diagnostics/package')
    assert r.status_code == 200 and r.headers['content-type'] == 'application/zip'
    with zipfile.ZipFile(io.BytesIO(r.content)) as z:
        text = '\n'.join(z.read(n).decode('utf-8') for n in z.namelist())
    forbidden = [secret, 'jan.kowalski@firma.pl', 'C:\\Users\\jan', 'sharepoint.com', 'abcdefghijklmnopqrstuvwxyz123456', 'Poufna treść', '778899',
                 'poufny temat', PID, uat_project.NAME, 'uat-kierownik', 'uat-operator', 'Silnik przenośnika sprężarek', 'SN-000731',
                 str(lay.home), 'Uzytkownik-UAT-2026', 'Admin-UAT-Haslo-2026']
    leaked = [f for f in forbidden if f in text]
    assert not leaked, leaked
    assert '"projects": 1' in text  # projects only as counts and P1… aliases, never their identifiers
    assert 'scrypt' not in text and 'password_hash' not in text and not any(n.endswith(('.sqlite', '.xlsx')) for n in zipfile.ZipFile(io.BytesIO(r.content)).namelist())
    conn = ctl(plant)
    try:
        assert audit_count(conn, 'DIAGNOSTIC_PACKAGE_EXPORTED') == 1
    finally:
        conn.close()
