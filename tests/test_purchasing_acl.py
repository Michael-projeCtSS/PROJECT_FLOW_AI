"""PF-001 (CT-01): the purchasing dashboard applies the shared material ACL from project_flow/acl.py.

Synthetic DEMO-C records from two departments (Zaopatrzenie = PURCHASING, Rozruch = COMMISSIONING), checked through the
plain HTTP dashboard. The rendered materials table is compared with acl.visible() on allowed and forbidden records:
the project manager sees the full projection; purchasing sees only materials the policy allows, and for an allowed
material linked to a task it may not see, neither the task's id, title and due date nor the ETA-vs-due risk appear.
"""
import copy
import html
import json
import re
from datetime import date

import pytest

from project_flow import acl, copilot, demo
from project_flow.store import connect, ingest_project
from project_flow.web import data as web_data
from project_flow.web.demo_setup import prepare_demo
from test_approvals import dbs, user
from test_web import PASSWORD, login, make_client

PID = demo.PROJECT
# A commissioning task purchasing has no link to (no dependency, no handoff): unique id, title and due date.
HIDDEN_TASK = ('C-CO-07', 'Próby SAT pętli bezpieczeństwa', '2026-12-11')
VISIBLE = ('M-PU-11', 'C-PU-01', 'Przetworniki ciśnienia do szafy', 'Zaopatrzenie', 'ORDERED', '2026-12-03')
FOREIGN = ('M-CO-12', 'C-CO-01', 'Kalibrator pętli prądowej', 'Rozruch', 'SHORTAGE', '2026-12-01')
HIDDEN_LINK = ('M-PU-13', HIDDEN_TASK[0], 'Zawory odcinające kulowe', 'Zaopatrzenie', 'SHORTAGE', '2026-12-14')
LABELS = {'SHORTAGE': 'Brak materiału', 'ETA_PASSED': 'ETA minęła', 'ETA_AFTER_TASK_DUE': 'ETA po terminie zadania',
          'ETA_UNKNOWN': 'Brak ETA'}


@pytest.fixture(scope='module')
def plant(tmp_path_factory):
    ws = prepare_demo(tmp_path_factory.mktemp('purchasing-acl'), password=PASSWORD)
    data = demo.base_data()
    tid, title, due = HIDDEN_TASK
    data['Tasks'].append([PID, tid, title, 'Rozruch', 'Commissioning lead', 'TODO', due, '2026-11-27', None, None, None, 'NO'])
    data['Materials'] += [list(VISIBLE), list(FOREIGN), list(HIDDEN_LINK)]
    demo.write_workbook(ws['root'] / demo.SOURCE, data)
    conn = connect(ws['data_db'])
    ingest_project(conn, ws['root'], PID, date(2026, 11, 28), demo.REPORT_NOW)
    conn.close()
    make_client(ws)  # migrates the registry into the control database (as on first start)
    return ws


def dashboard_page(ws, username: str) -> str:
    client = make_client(ws)
    assert login(client, username).status_code == 303
    response = client.get(f'/p/{PID}/dashboard')
    assert response.status_code == 200
    return response.text


def material_rows(page: str) -> dict[str, str]:
    """material_id -> rendered (unescaped) row of the dashboard's materials table."""
    section = page.split('id="materials"', 1)[1].split('</section>', 1)[0]
    rows = {}
    for row in re.findall(r'<tr><td>(.*?)</tr>', section, re.S):
        mid = re.search(r'<span>([^<]+)</span>', row).group(1)
        rows[html.unescape(mid)] = html.unescape(row)
    return rows


def model(ws, role: str):
    """The authoritative project state and the shared ACL scope for a role, as the dashboard request sees them."""
    conn = connect(ws['data_db'])
    try:
        access = web_data.access_for({'projects': {PID: role}}, PID, ws['root'])
        _, state = web_data.snapshot(conn, access, demo.REPORT_NOW)
        view = web_data.dashboard(conn, ws['root'], access, demo.REPORT_NOW)
    finally:
        conn.close()
    return state, acl.scope_for(access.entry, role), view


def test_synthetic_records_cover_allowed_and_forbidden_cases(plant):
    state, scope, _ = model(plant, 'PURCHASING')
    assert acl.visible(state, 'Material', VISIBLE[0], scope) and acl.visible(state, 'Task', VISIBLE[1], scope)
    assert not acl.visible(state, 'Material', FOREIGN[0], scope)
    assert acl.visible(state, 'Material', HIDDEN_LINK[0], scope) and not acl.visible(state, 'Task', HIDDEN_TASK[0], scope)


def test_purchasing_dashboard_renders_only_what_the_material_acl_allows(plant):
    page = dashboard_page(plant, 'zakupy')
    text = html.unescape(page)
    rows = material_rows(page)
    state, scope, _ = model(plant, 'PURCHASING')
    tasks = web_data.of(state, 'Task')
    for mid, m in web_data.of(state, 'Material').items():
        if not acl.visible(state, 'Material', mid, scope):  # forbidden record: nowhere in the HTML
            assert mid not in rows and mid not in text and m['description'] not in text, mid
            continue
        assert mid in rows and m['description'] in rows[mid], mid
        task = tasks.get(m['task_id'], {})
        if acl.visible(state, 'Task', m['task_id'], scope):
            assert m['task_id'] in rows[mid] and task['title'] in rows[mid], mid
        else:  # allowed material, invisible linked task: no id, title or due date of that task
            assert m['task_id'] not in rows[mid], mid
            if task:
                assert task['title'] not in rows[mid] and task['due_date'] not in rows[mid], mid
    tid, title, due = HIDDEN_TASK
    assert tid not in text and title not in text and due not in text
    # material data and the remaining risks stay; the ETA-vs-confidential-due relation is not disclosed
    assert HIDDEN_LINK[5] in rows[HIDDEN_LINK[0]] and LABELS['SHORTAGE'] in rows[HIDDEN_LINK[0]]
    assert LABELS['ETA_AFTER_TASK_DUE'] not in rows[HIDDEN_LINK[0]]
    # a visible linked task keeps its due date and its ETA-vs-due risk
    assert '2026-11-28' in rows[VISIBLE[0]] and LABELS['ETA_AFTER_TASK_DUE'] in rows[VISIBLE[0]]


def test_purchasing_view_model_carries_no_forbidden_material_or_hidden_task_fields(plant):
    _, _, view = model(plant, 'PURCHASING')
    payload = json.dumps(view['materials'], ensure_ascii=False)
    tid, title, due = HIDDEN_TASK
    assert FOREIGN[0] not in payload and FOREIGN[2] not in payload
    assert tid not in payload and title not in payload and due not in payload
    hidden = next(m for m in view['materials'] if m['material_id'] == HIDDEN_LINK[0])
    assert hidden['reasons'] == ['SHORTAGE'] and hidden['description'] == HIDDEN_LINK[2] and hidden['eta'] == HIDDEN_LINK[5]


def test_project_manager_dashboard_keeps_the_full_material_projection(plant):
    page = dashboard_page(plant, 'kierownik')
    rows = material_rows(page)
    state, scope, _ = model(plant, 'PROJECT_MANAGER')
    tasks = web_data.of(state, 'Task')
    materials = web_data.of(state, 'Material')
    assert set(rows) == set(materials) and {VISIBLE[0], FOREIGN[0], HIDDEN_LINK[0]} <= set(rows)
    for mid, m in materials.items():
        assert acl.visible(state, 'Material', mid, scope)
        task = tasks[m['task_id']]
        assert m['description'] in rows[mid] and m['task_id'] in rows[mid] and task['title'] in rows[mid], mid
        assert (task.get('due_date') or 'brak') in rows[mid], mid
    tid, title, due = HIDDEN_TASK
    assert LABELS['ETA_AFTER_TASK_DUE'] in rows[HIDDEN_LINK[0]] and LABELS['SHORTAGE'] in rows[HIDDEN_LINK[0]]
    assert FOREIGN[2] in rows[FOREIGN[0]] and title in rows[HIDDEN_LINK[0]] and due in rows[HIDDEN_LINK[0]]


def test_hidden_task_data_cannot_change_the_purchasing_view(plant):
    """Non-interference: risks are computed on the ACL projection, so editing an invisible task (title, due date that
    would flip ETA_AFTER_TASK_DUE) changes nothing purchasing can observe, while the manager's view does change."""
    state, scope, _ = model(plant, 'PURCHASING')
    _, pm_scope, _ = model(plant, 'PROJECT_MANAGER')
    today = demo.REPORT_NOW.date()
    edited = copy.deepcopy(state)
    edited[('Task', HIDDEN_TASK[0])].update(title='Inny tytuł', due_date='2026-12-31')  # ETA no longer after due
    assert web_data.materials(edited, scope, today) == web_data.materials(state, scope, today)
    assert web_data.materials(edited, pm_scope, today) != web_data.materials(state, pm_scope, today)


def test_shared_projection_removes_links_to_invisible_tasks(plant):
    state, scope, _ = model(plant, 'PURCHASING')
    view = acl.filter_state(state, scope)
    assert view[('Material', HIDDEN_LINK[0])]['task_id'] == '' and view[('Material', VISIBLE[0])]['task_id'] == VISIBLE[1]
    assert ('Material', FOREIGN[0]) not in view and ('Task', HIDDEN_TASK[0]) not in view
    for (kind, key), fields in view.items():  # no visible record points at a task outside the projection
        if kind == 'Material' and fields.get('task_id'):
            assert ('Task', fields['task_id']) in view, key
        if kind == 'Change':
            assert all(('Task', t.strip()) in view for t in fields.get('affected_task_ids', '').split(',') if t.strip()), key
    pm_state, pm_scope, _ = model(plant, 'PROJECT_MANAGER')
    assert acl.filter_state(pm_state, pm_scope) == pm_state  # the coordinator keeps the full projection


def test_copilot_material_answer_follows_the_same_projection(plant):
    ctl, data = dbs(plant)
    try:
        answer, ctx = copilot.ask(ctl, data, user(ctl, 'zakupy'), PID, 'Jakich materiałów brakuje?', demo.REPORT_NOW)
        pm_answer, _ = copilot.ask(ctl, data, user(ctl, 'kierownik'), PID, 'Jakich materiałów brakuje?', demo.REPORT_NOW)
    finally:
        ctl.close()
        data.close()
    text, pm_text = '\n'.join(answer.lines), '\n'.join(pm_answer.lines)
    cited = json.dumps(ctx.evidence, ensure_ascii=False, default=str)
    tid, title, due = HIDDEN_TASK
    assert HIDDEN_LINK[0] in text and FOREIGN[0] not in text and FOREIGN[2] not in text
    assert tid not in text + cited and title not in text and due not in text
    assert all(tid not in json.dumps(v, ensure_ascii=False) for v in ctx.raw.values())
    assert tid in pm_text and FOREIGN[0] in pm_text


def test_revoked_role_loses_the_materials_on_the_next_request(tmp_path):
    """CT-01: a role change is effective on the very next request of an existing session (no cached projection)."""
    from project_flow import control
    ws = prepare_demo(tmp_path, password=PASSWORD)
    client = make_client(ws)
    assert login(client, 'zakupy').status_code == 303
    assert 'M-01' in client.get(f'/p/{PID}/dashboard').text
    ctl, data = dbs(ws)
    try:
        control.set_project_role(ctl, user(ctl, 'admin'), user(ctl, 'zakupy')['id'], PID, None)
    finally:
        ctl.close()
        data.close()
    response = client.get(f'/p/{PID}/dashboard')
    assert response.status_code == 403 and 'M-01' not in response.text
