"""Sprint 09 / ETAP I: the information center (a projection of the existing routing queue, reminders and approval
cases — no second notification system), access requests surfaced to administrators, and break-glass grants that
expire on the real clock (read-time enforcement + maintenance cleanup, audited)."""
import re
from datetime import datetime, timedelta, timezone

import pytest

from project_flow import control, maintenance, store, uat_project, workspace
from project_flow.web import auth
from test_uat import PID, plant  # noqa: F401


def refresh_after_electrical_done(plant):
    uat_project.write_files(plant['lay'].root, electrical_done=True, doc_revision='B')
    plant['admin'].post(f'/admin/projects/{PID}/refresh', {}, page_url=f'/admin/sources?project={PID}')


def test_information_center_groups_explains_and_links(plant):
    refresh_after_electrical_done(plant)
    page = plant['users']['uat-automatyk'].get(f'/p/{PID}/notifications').text
    assert 'Centrum informacji' in page and 'Dlaczego Ty:' in page and 'Do zrobienia:' in page
    assert 'Zatwierdzenie' in page and re.search(r'href="/approvals/AC-\d+"', page)  # the handoff case to decide
    assert 'Zaplanowane (bez wysyłki)' in page  # the technical queue is still available, collapsed
    assert 'Utworzono stan bazowy' not in page.split('Kolejka powiadomień', 1)[0]  # technical events hidden by default
    technical = plant['users']['uat-automatyk'].get(f'/p/{PID}/notifications?technical=1').text
    assert technical.count('class="attention-mark') >= page.count('class="attention-mark')
    only = plant['users']['uat-automatyk'].get(f'/p/{PID}/notifications?category=APPROVAL').text
    marks = re.findall(r'<span class="badge \w+ plain">([^<]+)</span> ', only.split('Kolejka powiadomień', 1)[0])
    assert marks and set(marks) == {'Zatwierdzenie'}


def test_info_center_groups_repeated_events_about_one_record():
    ws = workspace.Workspace('P', 'PROJECT_MANAGER', None, datetime(2026, 11, 30).date(), {('Task', 'T-1'): {'due_date': '2026-12-01',
                             'department': 'Montaż', 'owner': 'Lider'}}, {}, {}, [])
    queue = [{'event_type': 'TASK_DUE_DATE_CHANGED', 'entity': 'Task T-1', 'old': '2026-11-28', 'new': '2026-12-01', 'at_local': '30.11.2026 10:00'},
             {'event_type': 'TASK_DUE_DATE_CHANGED', 'entity': 'Task T-1', 'old': '2026-11-25', 'new': '2026-11-28', 'at_local': '29.11.2026 10:00'},
             {'event_type': 'BASELINE_CREATED', 'entity': 'Snapshot x', 'old': '', 'new': '', 'at_local': '28.11.2026 10:00'}]
    (g,) = workspace.info_center(ws, queue, [])
    assert g['category'] == 'DEADLINE' and g['count'] == 2 and g['deadline'] == '2026-12-01' and g['who'] == 'Montaż · Lider'
    assert len(workspace.info_center(ws, queue, [], technical=True)) == 2


def ctl(plant):
    return auth.connect(plant['lay'].auth_db)


def audit(conn, action):
    return conn.execute('SELECT target, old_json, new_json FROM audit_log WHERE action = ? ORDER BY id', (action,)).fetchall()


def test_emergency_access_expires_at_read_time_and_maintenance_restores_the_previous_role(plant):
    conn = ctl(plant)
    try:
        with pytest.raises(control.ControlError, match='od 1 do 24'):  # Sprint 10 pilot policy: 24 h at most (was 72 h)
            control.emergency_access(conn, 'uat-zakupy', PID, 'PROJECT_MANAGER', 'kierownik niedostępny w delegacji', hours=25)
        past = datetime.now(timezone.utc) - timedelta(hours=3)
        expires = control.emergency_access(conn, 'uat-zakupy', PID, 'PROJECT_MANAGER', 'kierownik niedostępny w delegacji', hours=1, now=past)
        assert expires < store.utc_stamp(datetime.now(timezone.utc))
        assert conn.execute("SELECT role FROM user_projects up JOIN users u ON u.id = up.user_id WHERE u.username = 'uat-zakupy'").fetchone()[0] \
            == 'PROJECT_MANAGER'  # still in the table until maintenance runs ...
    finally:
        conn.close()
    page = plant['users']['uat-zakupy'].get(f'/p/{PID}/dashboard').text  # ... but it no longer counts
    assert 'Decyzje do podjęcia' not in page and 'Materiały do zamówienia' in page
    conn = ctl(plant)
    data = store.connect(plant['lay'].data_db)
    try:
        report = maintenance.run_once(conn, data, datetime(2026, 11, 28, tzinfo=timezone.utc))  # a frozen business clock does not matter
        assert report['emergency_expired'] == 1
        role = conn.execute("SELECT role FROM user_projects up JOIN users u ON u.id = up.user_id WHERE u.username = 'uat-zakupy'").fetchone()[0]
        assert role == 'PURCHASING'
        ((target, old, new),) = audit(conn, 'EMERGENCY_ACCESS_EXPIRED')
        assert target == 'uat-zakupy' and 'PROJECT_MANAGER' in old and 'PURCHASING' in new
        assert control.emergency_grants(conn) == []
    finally:
        conn.close()
        data.close()


def test_active_grant_is_listed_for_administrators_and_a_changed_role_is_not_reverted(plant):
    conn = ctl(plant)
    try:
        control.emergency_access(conn, 'uat-montaz', PID, 'COMMISSIONING', 'rozruch nocny, brak drugiej osoby', hours=2)
    finally:
        conn.close()
    page = plant['admin'].get('/admin').text
    assert 'Dostęp awaryjny: uat-montaz' in page and 'wygasa' in page and 'wraca rola Montaż' in page
    conn = ctl(plant)
    try:  # the role is changed meanwhile through the regular path: expiry ends the grant without touching it
        conn.execute("UPDATE user_projects SET role = 'ASSEMBLY' WHERE user_id = (SELECT id FROM users WHERE username = 'uat-montaz')")
        conn.execute("UPDATE emergency_grants SET expires_at = '2000-01-01T00:00:00Z' WHERE ended_at IS NULL")
        assert control.expire_emergency(conn, datetime.now(timezone.utc)) == 1
        assert conn.execute('SELECT end_reason FROM emergency_grants ORDER BY id DESC LIMIT 1').fetchone()[0] == 'SUPERSEDED'
    finally:
        conn.close()


def test_pending_access_requests_are_surfaced_to_administrators(plant):
    conn = ctl(plant)
    try:
        uid = conn.execute("SELECT id FROM users WHERE username = 'admin'").fetchone()[0]
        conn.execute("INSERT INTO access_requests (kind, target_user_id, project_id, payload_json, requested_by, requested_by_id, requested_at, "
                     "expires_at) VALUES ('PROJECT_ROLE', ?, ?, '{}', 'admin', ?, '2026-11-30T00:00:00Z', '2999-01-01T00:00:00Z')", (uid, PID, uid))
    finally:
        conn.close()
    page = plant['admin'].get('/admin').text
    assert 'Wnioski o dostęp czekające na drugą osobę: 1' in page and 'class="nav-count"' in page
    assert 'class="nav-count"' not in plant['users']['uat-kierownik'].get(f'/p/{PID}/dashboard').text
