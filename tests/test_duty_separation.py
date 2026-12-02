"""A01 (Alpha 2 final hardening): separation of duties over the whole account lifecycle, through HTTP.

The UAT plant ZK-L3 is configured by ONE administrator (first-run wizard): BOOTSTRAP — configurable, every privileged
change marked in the audit. A second administrator added at the OS console (issuer `console`) is independent of the
first; from then on (ENFORCED, for good) project roles, data operators, MAIL_TRIAGE, ADMIN role and accounts, resets
and reactivations of privileged accounts are requests a second, independent administrator approves. Bypass attempts:
a puppet account whose password the requester knows, taking over an account by a password reset, approving one's own
request, approving through a puppet administrator, self-grants, deactivating the other administrator.
Tests run in file order on one module fixture (each builds on the previous state).
"""
import re
import sqlite3

from project_flow import control, ops
from project_flow.web import auth
from test_uat import ADMIN_PASSWORD, PID, Browser, csrf, plant  # noqa: F401  (module fixture: the UAT plant)

TEMP = re.compile(r'(?:Hasło tymczasowe \(pokazywane jednorazowo\)|jednorazowo, tylko dla Ciebie\)): <code>([^<]+)</code>')
ADMIN2_PASSWORD = 'Drugi-Admin-Konsola-2026'


def db(plant):
    return auth.connect(plant['lay'].auth_db)


def uid(plant, username):
    conn = db(plant)
    try:
        return conn.execute('SELECT id FROM users WHERE username = ?', (username,)).fetchone()[0]
    finally:
        conn.close()


def login(plant, username, password):
    b = Browser(plant['app'])
    page = b.c.get('/login').text
    r = b.c.post('/login', data={'csrf': csrf(page), 'username': username, 'password': password}, follow_redirects=False)
    return b, r.status_code


def pending(plant):
    conn = db(plant)
    try:
        return {r['id']: r for r in control.access_requests(conn, 'PENDING')}
    finally:
        conn.close()


def audit_actions(plant, action):
    conn = db(plant)
    try:
        return [(a, t, n) for a, t, n in conn.execute('SELECT actor, target, new_json FROM audit_log WHERE action = ?', (action,))]
    finally:
        conn.close()


def test_01_one_administrator_can_configure_a_new_installation_and_it_is_marked(plant):
    admin = plant['admin']
    page = admin.get('/admin/access-requests').text
    assert 'nieaktywny (BOOTSTRAP)' in page and '--add-user' in page
    grants = audit_actions(plant, 'PROJECT_ACCESS_GRANTED')
    assert grants and all('"duty_separation": "BOOTSTRAP"' in (n or '') for _, _, n in grants)  # the UAT roles, marked
    r = admin.post(f"/admin/users/{uid(plant, 'admin')}", {'action': 'triage_on'})  # unassigned mail for oneself
    assert r.status_code == 400 and 'własnemu kontu' in r.text


def test_02_second_independent_administrator_from_the_console_enforces_separation(plant):
    conn = db(plant)
    try:
        control.console_create_user(conn, 'admin2', 'Drugi administrator', ADMIN2_PASSWORD, 'ADMIN')
        assert control.duty_mode(conn) == 'ENFORCED'
        assert conn.execute('SELECT duty_separation FROM organization WHERE id = 1').fetchone()[0] == 'ENFORCED'
    finally:
        conn.close()
    admin2, status = login(plant, 'admin2', ADMIN2_PASSWORD)
    assert status == 303
    plant['admin2'] = admin2
    assert 'wymuszony' in plant['admin'].get('/admin/access-requests').text


def test_03_puppet_account_of_the_requester_never_gets_content(plant):
    admin, admin2 = plant['admin'], plant['admin2']
    page = admin.post('/admin/users', {'username': 'figurant', 'display_name': 'Figurant', 'system_role': 'USER'}).text
    known = TEMP.search(page).group(1)  # the requester knows this password
    puppet, status = login(plant, 'figurant', known)
    assert status == 303
    r = admin.post(f"/admin/users/{uid(plant, 'figurant')}", {'action': 'grant', 'project_id': PID, 'role': 'PROJECT_MANAGER'})
    assert r.status_code == 202 and 'Wniosek' in r.text
    assert puppet.c.get(f'/p/{PID}/dashboard', follow_redirects=False).status_code in (303, 403)  # no role yet
    (request_id,) = [k for k, v in pending(plant).items() if v['kind'] == 'PROJECT_ROLE' and v['target']['username'] == 'figurant']
    own = admin.post(f'/admin/access-requests/{request_id}', {'action': 'approve'}, page_url='/admin/access-requests')
    assert own.status_code == 400 and 'inny administrator' in own.text  # nobody approves their own request
    approved = admin2.post(f'/admin/access-requests/{request_id}', {'action': 'approve'}, page_url='/admin/access-requests')
    assert approved.status_code == 200 and 'Wniosek zatwierdzony' in approved.text
    new_password = TEMP.search(approved.text).group(1)  # re-issued to the approver: the requester's knowledge is void
    assert new_password != known
    assert puppet.c.get(f'/p/{PID}/dashboard', follow_redirects=False).headers.get('location') == '/login'  # session gone
    assert login(plant, 'figurant', known)[1] != 303 and login(plant, 'figurant', new_password)[1] == 303


def test_04_password_reset_of_a_privileged_account_needs_a_second_administrator(plant):
    admin, admin2 = plant['admin'], plant['admin2']
    pm_session = plant['users']['uat-kierownik']
    r = admin.post(f"/admin/users/{uid(plant, 'uat-kierownik')}", {'action': 'reset'})
    assert r.status_code == 202 and not TEMP.search(r.text) and '<code>' not in r.text.split('Wniosek', 1)[1][:400]
    assert pm_session.c.get(f'/p/{PID}/dashboard', follow_redirects=False).status_code == 200  # nothing changed yet
    (request_id,) = [k for k, v in pending(plant).items() if v['kind'] == 'PASSWORD_RESET']
    approved = admin2.post(f'/admin/access-requests/{request_id}', {'action': 'approve'}, page_url='/admin/access-requests')
    temp = TEMP.search(approved.text).group(1)  # shown to the approver only
    assert pm_session.c.get(f'/p/{PID}/dashboard', follow_redirects=False).headers.get('location') == '/login'  # sessions ended
    assert temp not in admin.get('/admin/access-requests').text
    user, status = login(plant, 'uat-kierownik', temp)
    assert status == 303
    r = user.post('/account/password', {'current': temp, 'new': ADMIN_PASSWORD, 'confirm': ADMIN_PASSWORD}, follow_redirects=False)
    assert r.status_code in (200, 303)
    plant['users']['uat-kierownik'] = user


def test_05_administrator_accounts_and_promotions_need_approval(plant):
    admin, admin2 = plant['admin'], plant['admin2']
    r = admin.post('/admin/users', {'username': 'admin3', 'display_name': 'Trzeci administrator', 'system_role': 'ADMIN'})
    assert r.status_code == 202
    conn = db(plant)
    try:
        assert conn.execute("SELECT 1 FROM users WHERE username = 'admin3'").fetchone() is None
    finally:
        conn.close()
    r = admin.post(f"/admin/users/{uid(plant, 'uat-elektryk')}", {'action': 'update', 'display_name': 'Projektant elektryk L3',
                                                                 'system_role': 'ADMIN', 'department_id': ''})
    assert r.status_code == 202
    conn = db(plant)
    try:
        assert conn.execute("SELECT system_role FROM users WHERE username = 'uat-elektryk'").fetchone()[0] == 'USER'
    finally:
        conn.close()
    r = admin.post(f"/admin/users/{uid(plant, 'uat-zakupy')}", {'action': 'triage_on'})  # unassigned mail for someone else
    assert r.status_code == 202
    for rid, req in pending(plant).items():
        if req['kind'] == 'CREATE_ADMIN':
            approved = admin2.post(f'/admin/access-requests/{rid}', {'action': 'approve'}, page_url='/admin/access-requests')
            assert approved.status_code == 200 and TEMP.search(approved.text)
    conn = db(plant)
    try:
        assert conn.execute("SELECT credential_issuer, system_role FROM users WHERE username = 'admin3'").fetchone() == ('admin2', 'ADMIN')
    finally:
        conn.close()


def test_06_a_puppet_administrator_cannot_approve_for_its_issuer(plant):
    admin, admin2 = plant['admin'], plant['admin2']
    r = admin2.post('/admin/users', {'username': 'pomocnik', 'display_name': 'Pomocnik admina', 'system_role': 'ADMIN'})
    assert r.status_code == 202
    (create,) = [k for k, v in pending(plant).items() if v['kind'] == 'CREATE_ADMIN']
    approved = admin.post(f'/admin/access-requests/{create}', {'action': 'approve'}, page_url='/admin/access-requests')
    temp = TEMP.search(approved.text).group(1)  # 'pomocnik' was issued by admin: not independent of admin
    puppet, status = login(plant, 'pomocnik', temp)
    assert status == 303
    puppet.post('/account/password', {'current': temp, 'new': 'Pomocnik-Haslo-2026', 'confirm': 'Pomocnik-Haslo-2026'}, follow_redirects=False)
    (promotion,) = [k for k, v in pending(plant).items() if v['kind'] == 'ADMIN_ROLE']  # requested by admin in test 05
    r = puppet.post(f'/admin/access-requests/{promotion}', {'action': 'approve'}, page_url='/admin/access-requests')
    assert r.status_code == 400 and 'nie są niezależni' in r.text
    assert audit_actions(plant, 'ACCESS_REQUEST_APPROVAL_DENIED')


def test_07_emergency_access_only_from_the_console_and_audited(plant):
    home = str(plant['lay'].home)
    assert ops.main(['emergency-access', '--home', home, '--username', 'uat-zakupy', '--project', PID, '--reason', 'krótko']) == 2
    assert ops.main(['emergency-access', '--home', home, '--username', 'uat-zakupy', '--project', PID, '--role', 'PROJECT_MANAGER',
                     '--reason', 'kierownik niedostępny, decyzja PO z 30.11']) == 0
    ((actor, target, new),) = audit_actions(plant, 'EMERGENCY_ACCESS_GRANTED')
    assert actor == 'console' and target == 'uat-zakupy' and 'kierownik niedostępny' in new


def test_08_deactivating_the_other_administrator_does_not_reopen_bootstrap(plant):
    admin = plant['admin']
    assert admin.post(f"/admin/users/{uid(plant, 'admin2')}", {'action': 'deactivate'}).status_code == 200
    conn = db(plant)
    try:
        assert control.duty_mode(conn) == 'ENFORCED'
    finally:
        conn.close()
    r = admin.post(f"/admin/users/{uid(plant, 'uat-rozruch')}", {'action': 'grant', 'project_id': PID, 'role': 'ASSEMBLY'})
    assert r.status_code == 202  # still a request, which nobody but an independent administrator can approve
    r = admin.post(f"/admin/users/{uid(plant, 'admin2')}", {'action': 'activate'})
    assert r.status_code == 202  # reactivating a privileged account is a request too
