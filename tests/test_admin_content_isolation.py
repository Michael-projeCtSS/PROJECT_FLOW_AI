"""PF-002 (CT-02): technical administration is separated from the content of project sources.

On the UAT plant ZK-L3 the technical administrator (no project role, not a data operator) configures sources but never
receives sheet names, cells, samples, status values, previews or invalid-row details — neither when starting nor when
resuming/refreshing a wizard step with a known file hash. The data operator, designated by ANOTHER administrator,
keeps the workflow. Self-granting a project role or the operator designation is refused and audited; withdrawing the
designation after a preview prevents the later approval (checked in the commit transaction).
"""
import re
from datetime import datetime, timezone

import pytest

from project_flow import connect, control, store, uat_project
from project_flow.web import auth
from test_connect_web import state_of
from test_uat import OPERATOR, PID, csrf, plant  # noqa: F401  (module fixture: the UAT plant)

CELLS = ('Silnik przenośnika sprężarek', 'SN-000731', 'Przetwornik ciśnienia 0–16 bar', 'TT-1202')  # synthetic device sheet
DEVICES = uat_project.WORKBOOKS['devices']


def ids(plant):
    conn = auth.connect(plant['lay'].auth_db)
    try:
        return dict(conn.execute('SELECT username, id FROM users').fetchall())
    finally:
        conn.close()


def no_content(text: str) -> bool:
    return not any(cell in text for cell in CELLS) and 'Urządzenia' not in text


def operator_upload(plant):
    """Step 3 -> 4 as the operator: the uploaded copy's hash (the admin will try to resume with it)."""
    op = plant['operator']
    page = op.c.post(f"/admin/sources/{plant['sids']['devices']}/import/upload", data={'csrf': csrf(op.get(f'/admin/sources?project={PID}').text)},
                     files={'file': ('plik.xlsx', uat_project.workbook_bytes(DEVICES), 'application/octet-stream')})
    assert page.status_code == 200 and 'Krok 4 z 10' in page.text and 'Urządzenia' in page.text  # operator sees the sheet list
    return state_of(page.text)


def test_technical_admin_gets_no_source_content_in_any_wizard_step(plant):
    admin, sid = plant['admin'], plant['sids']['devices']
    url = f'/admin/sources/{sid}/import'
    st = operator_upload(plant)
    token = csrf(admin.get(f'/admin/sources?project={PID}').text)
    attempts = [admin.get(url),
                admin.c.post(f'{url}/upload', data={'csrf': token}, files={'file': ('plik.xlsx', uat_project.workbook_bytes(DEVICES), 'application/octet-stream')}),
                admin.c.post(url, data={'csrf': token, 'step': '3', 'action': 'monitored'}),
                admin.c.post(url, data={'csrf': token, 'step': '4', 'sheet': 'Urządzenia', 'action': 'next', **st}),
                admin.c.post(url, data={'csrf': token, 'step': '5', 'header_row': '1', 'action': 'refresh', **st}),
                admin.c.post(url, data={'csrf': token, 'step': '9', 'action': 'next', **st})]
    for r in attempts:
        assert r.status_code == 400 and 'operator danych' in r.text and no_content(r.text), r.text[:400]
    source_page = admin.get(f'/admin/sources/{sid}').text  # technical page: mapping configuration, no cells or record ids
    assert not any(cell in source_page for cell in CELLS) and 'M-1101' not in source_page
    assert admin.get(f'/admin/sources?project={PID}').status_code == 200


def test_designated_operator_keeps_the_workflow(plant):
    op, sid = plant['operator'], plant['sids']['devices']
    url = f'/admin/sources/{sid}/import'
    token = csrf(op.get(f'/admin/sources?project={PID}').text)
    page = op.c.post(url, data={'csrf': token, 'step': '3', 'action': 'monitored'})
    assert page.status_code == 200 and 'Krok 4 z 10' in page.text
    page = op.c.post(url, data={'csrf': token, 'step': '4', 'sheet': DEVICES['sheet'], 'action': 'next', **state_of(page.text)})
    assert 'Krok 5 z 10' in page.text and 'SN-000731' in page.text  # cells of the header-row preview


def test_self_granted_access_is_refused_and_audited(plant):
    admin, uid = plant['admin'], ids(plant)
    r = admin.post(f"/admin/users/{uid['admin']}", {'action': 'grant', 'project_id': PID, 'role': 'PROJECT_MANAGER'})
    assert r.status_code == 400 and 'własnemu kontu' in r.text
    r = admin.post(f"/admin/users/{uid['admin']}", {'action': 'operator_on', 'project_id': PID})
    assert r.status_code == 400 and 'własnemu kontu' in r.text
    conn = auth.connect(plant['lay'].auth_db)
    try:
        assert conn.execute('SELECT count(*) FROM user_projects WHERE user_id = ?', (uid['admin'],)).fetchone()[0] == 0
        assert not control.source_operator(conn, control.user(conn, uid['admin']), PID)
        denied = {a for (a,) in conn.execute("SELECT action FROM audit_log WHERE result = 'DENIED' AND actor = 'admin'")}
        assert {'PROJECT_ACCESS_SELF_GRANT_DENIED', 'SOURCE_OPERATOR_SELF_GRANT_DENIED'} <= denied
        granted = conn.execute("SELECT actor, target FROM audit_log WHERE action = 'SOURCE_OPERATOR_GRANTED' AND project_id = ?", (PID,)).fetchall()
        assert ('admin', OPERATOR) in granted  # the delegation itself is audited
        admin_actor = control.user(conn, uid['admin'])
        with pytest.raises(control.ControlError, match='własnemu kontu'):
            control.create_project(conn, admin_actor, plant['lay'].root, {
                'project_id': 'ZK-SELF', 'name': 'Samonadanie', 'status': 'ACTIVE', 'manager_user_id': str(uid['admin']),
                'departments': [str(d) for (d,) in conn.execute('SELECT id FROM departments')], 'source_path': uat_project.PRIMARY})
    finally:
        conn.close()


def test_withdrawn_designation_after_preview_blocks_the_approval(plant):
    admin, op, sid, uid = plant['admin'], plant['operator'], plant['sids']['devices'], ids(plant)
    url = f'/admin/sources/{sid}/import'
    changed = {**DEVICES, 'rows': [*DEVICES['rows'], ['M-1999', 'Nowe urządzenie', 'S12', 'SN-999999']]}
    token = csrf(op.get(f'/admin/sources?project={PID}').text)
    page = op.c.post(f'{url}/upload', data={'csrf': token}, files={'file': ('plik.xlsx', uat_project.workbook_bytes(changed), 'application/octet-stream')})
    for step, extra in (('4', {'sheet': DEVICES['sheet']}), ('5', {'header_row': '1'})):
        page = op.c.post(url, data={'csrf': token, 'step': step, 'action': 'next', **extra, **state_of(page.text)})
    headers = re.findall(r'aria-label="Pole dla kolumny ([^"]+)"', page.text)
    by_header = {h.casefold(): spec for h, spec in DEVICES['config']['columns'].items()}
    fields = {f'field__{i}': by_header.get(h.casefold(), {}).get('field', '') for i, h in enumerate(headers)}
    page = op.c.post(url, data={'csrf': token, 'step': '6', 'key': 'tag', 'action': 'next', **fields, **state_of(page.text)})
    for step in ('7', '8', '9'):
        page = op.c.post(url, data={'csrf': token, 'step': step, 'action': 'next', **state_of(page.text)})
    assert 'Krok 10 z 10' in page.text
    approval = re.search(r'name="token" value="([^"]+)"', page.text).group(1)
    data = store.connect(plant['lay'].data_db)
    before = data.execute('SELECT count(*) FROM snapshots').fetchone()[0]
    r = admin.post(f"/admin/users/{uid[OPERATOR]}", {'action': 'operator_off', 'project_id': PID})
    assert r.status_code == 200
    r = op.c.post(url, data={'csrf': token, 'step': '10', 'action': 'next', 'token': approval, **state_of(page.text)})
    assert r.status_code == 400 and 'operator danych' in r.text
    assert data.execute('SELECT count(*) FROM snapshots').fetchone()[0] == before
    data.close()
    r = admin.post(f"/admin/users/{uid[OPERATOR]}", {'action': 'operator_on', 'project_id': PID})  # restore for other tests
    assert r.status_code == 200


def test_commit_rechecks_the_designation_inside_its_transaction(plant):
    """Library level: a withdrawal committed between the preview and the reservation wins (no import)."""
    conn, data = auth.connect(plant['lay'].auth_db), store.connect(plant['lay'].data_db)
    try:
        uid = dict(conn.execute('SELECT username, id FROM users').fetchall())
        op_actor, admin_actor = control.user(conn, uid[OPERATOR]), control.user(conn, uid['admin'])
        src = connect.source(conn, plant['sids']['devices'])
        raw = uat_project.workbook_bytes({**DEVICES, 'rows': [*DEVICES['rows'], ['M-2001', 'Inne urządzenie', 'S12', 'SN-2001']]})
        now = datetime.now(timezone.utc)
        p = connect.preview(data, conn, src, raw, DEVICES['config'], now, actor=op_actor, security_now=now)
        control.set_source_operator(conn, admin_actor, uid[OPERATOR], PID, False)
        with pytest.raises(control.ControlError, match='operator danych'):
            connect.commit(data, conn, plant['lay'].root, src, p['token'], raw, op_actor, now.date(), now, None, security_now=now)
        assert conn.execute('SELECT state FROM import_previews WHERE token = ?', (p['token'],)).fetchone()[0] == 'PENDING'
        with pytest.raises(control.ControlError, match='operator danych'):  # and no new preview either
            connect.preview(data, conn, src, raw, DEVICES['config'], now, actor=op_actor, security_now=now)
        control.set_source_operator(conn, admin_actor, uid[OPERATOR], PID, True)
    finally:
        conn.close()
        data.close()
