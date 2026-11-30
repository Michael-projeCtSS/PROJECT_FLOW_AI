"""Sprint 09 / ETAP D: the 6-step new-project wizard — templates as editable values, a draft saved at every step and
resumable later, creation through the existing control.create_project / set_project_role (duty separation unchanged),
administrators only, CSRF on every step."""
import re

from project_flow import control, project_templates
from project_flow.web import auth
from test_uat import PID, csrf, plant  # noqa: F401


def ids(plant):
    conn = auth.connect(plant['lay'].auth_db)
    try:
        return dict(conn.execute('SELECT username, id FROM users').fetchall())
    finally:
        conn.close()


def step(admin, data, draft=None):
    page = admin.get('/admin/projects/wizard?template=automation').text
    form = {'csrf': csrf(page), **data}
    if draft:
        form['draft_id'] = str(draft)
    return admin.c.post('/admin/projects/wizard', data=form)


def draft_of(page: str) -> int:
    return int(re.search(r'name="draft_id" value="(\d+)"', page).group(1))


def test_templates_are_offered_and_only_admins_open_the_wizard(plant):
    page = plant['admin'].get('/admin/projects/wizard').text
    for tpl in project_templates.TEMPLATES.values():
        assert tpl['name'] in page
    assert plant['users']['uat-kierownik'].get('/admin/projects/wizard').status_code == 403
    step1 = plant['admin'].get('/admin/projects/wizard?template=automation').text
    assert 'Krok 1 z 6' in step1 and 'Automatyka przemysłowa' in step1
    assert plant['admin'].c.post('/admin/projects/wizard', data={'step': '1', 'action': 'next', 'project_id': 'X-1', 'name': 'Bez tokenu'}).status_code == 403


def test_draft_is_saved_at_every_step_and_can_be_resumed(plant):
    admin = plant['admin']
    dup = step(admin, {'step': '1', 'action': 'next', 'template': 'automation', 'project_id': PID, 'name': 'Duplikat'})
    assert dup.status_code == 400 and 'już istnieje' in dup.text
    r = step(admin, {'step': '1', 'action': 'next', 'template': 'automation', 'project_id': 'ZK-L4', 'name': 'Linia L4 (szkic)'})
    assert r.status_code == 200 and 'Krok 2 z 6' in r.text
    draft = draft_of(r.text)
    listing = admin.get('/admin/projects').text
    assert 'Niedokończone konfiguracje' in listing and 'Linia L4 (szkic)' in listing and f'/admin/projects/wizard?draft={draft}' in listing
    resumed = admin.get(f'/admin/projects/wizard?draft={draft}').text
    assert 'Krok 2 z 6' in resumed and 'Wznowiono szkic' in resumed
    other = plant['operator'].get(f'/admin/projects/wizard?draft={draft}').text  # another administrator's draft is not theirs
    assert 'Nie znaleziono otwartego szkicu' in other


def test_wizard_creates_the_project_through_the_existing_rules(plant):
    admin, uid = plant['admin'], ids(plant)
    r = step(admin, {'step': '1', 'action': 'next', 'template': 'automation', 'project_id': 'ZK-L5', 'name': 'Linia L5'})
    draft = draft_of(r.text)
    r = step(admin, {'step': '2', 'action': 'next', 'customer': 'Klient syntetyczny', 'planned_start': '2026-12-01', 'planned_end': '2027-03-31'}, draft)
    assert 'Krok 3 z 6' in r.text and f'value="{uid["admin"]}"' not in r.text.split('name="manager_user_id"', 1)[1].split('</select>', 1)[0]
    r = step(admin, {'step': '3', 'action': 'next', 'manager_user_id': str(uid['uat-kierownik']),
                     'p_user__0': str(uid['uat-elektryk']), 'p_role__0': 'ELECTRICAL_ENGINEERING'}, draft)
    assert 'Krok 4 z 6' in r.text and r.text.count('type="checkbox" name="departments"') >= 7
    assert r.text.count('checked') >= 7  # the template's departments that exist in the organisation are preselected
    dept_ids = re.findall(r'name="departments" value="(\d+)" checked', r.text)
    r = step(admin, {'step': '4', 'action': 'next', 'departments': dept_ids}, draft)
    assert 'Krok 5 z 6' in r.text and 'projects/ZK-L5/harmonogram.xlsx' in r.text  # a sensible, editable default
    bad = step(admin, {'step': '5', 'action': 'next', 'source_path': '../poza.xlsx'}, draft)
    assert bad.status_code == 400 and 'katalogu projects/' in bad.text
    r = step(admin, {'step': '5', 'action': 'next', 'source_path': 'projects/ZK-L5/harmonogram.xlsx'}, draft)
    assert 'Krok 6 z 6' in r.text and 'Linia L5' in r.text and 'Projektant elektryk L3 (Elektryka)' in r.text
    done = step(admin, {'step': '6', 'action': 'create'}, draft)
    assert done.status_code == 200 and 'Utworzono projekt' in done.text
    conn = auth.connect(plant['lay'].auth_db)
    try:
        project = next(p for p in control.projects(conn) if p['project_id'] == 'ZK-L5')
        assert len(project['departments']) == len(dept_ids) and project['sources'][0]['path'] == 'projects/ZK-L5/harmonogram.xlsx'
        roles = dict(conn.execute("SELECT u.username, p.role FROM user_projects p JOIN users u ON u.id = p.user_id WHERE p.project_id = 'ZK-L5'"))
        assert roles == {'uat-kierownik': 'PROJECT_MANAGER', 'uat-elektryk': 'ELECTRICAL_ENGINEERING'}  # BOOTSTRAP: granted directly
        assert conn.execute('SELECT state, project_id FROM project_drafts WHERE id = ?', (draft,)).fetchone() == ('CREATED', 'ZK-L5')
        assert conn.execute("SELECT count(*) FROM audit_log WHERE action = 'PROJECT_CREATED' AND target = 'ZK-L5'").fetchone()[0] == 1
    finally:
        conn.close()


def test_wizard_keeps_the_self_grant_refusal(plant):
    admin, uid = plant['admin'], ids(plant)
    r = step(admin, {'step': '1', 'action': 'next', 'template': 'custom', 'project_id': 'ZK-L6', 'name': 'Linia L6'})
    draft = draft_of(r.text)
    step(admin, {'step': '3', 'action': 'save', 'manager_user_id': str(uid['admin'])}, draft)  # crafted: the form does not offer self
    step(admin, {'step': '4', 'action': 'save', 'departments': [re.search(r'name="departments" value="(\d+)"', r.text) and '1']}, draft)
    step(admin, {'step': '5', 'action': 'save', 'source_path': 'projects/ZK-L6/harmonogram.xlsx'}, draft)
    refused = step(admin, {'step': '6', 'action': 'create'}, draft)
    assert refused.status_code == 400 and control.SELF_GRANT in refused.text
    conn = auth.connect(plant['lay'].auth_db)
    try:
        assert not conn.execute("SELECT 1 FROM projects WHERE project_id = 'ZK-L6'").fetchone()
    finally:
        conn.close()
