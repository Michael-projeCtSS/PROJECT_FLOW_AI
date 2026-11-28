"""Sprint 05 DEMO-D: the 16-step multi-source scenario, end to end (synthetic data, offline)."""
import pytest

from test_web import PASSWORD, login, make_client
from project_flow import demo_d
from project_flow.web.demo_setup import prepare_demo


@pytest.fixture(scope='module')
def steps(tmp_path_factory):
    return demo_d.run(tmp_path_factory.mktemp('demo-d'))


def test_scenario_has_sixteen_steps_and_admin_setup(steps):
    assert [s['step'] for s in steps] == list(range(1, 17))
    assert steps[0]['departments'] >= 6
    assert len(steps[1]['users']) == len(demo_d.PEOPLE) and 'PROJECT_MANAGER' in steps[2]['roles']


def test_four_workbooks_with_different_layouts_are_imported(steps):
    assert steps[3]['outcome'] == 'NEW'
    layouts = [(s['sheet'], s['header_row']) for s in steps[4:7]]
    assert all(s['outcome'] == 'NEW' and s['records'] > 0 for s in steps[4:7])
    assert len(set(layouts)) == 3 and {h for _, h in layouts} == {1, 2, 3}
    headers = [tuple(w['headers']) for w in demo_d.WORKBOOKS.values()]
    assert len(set(headers)) == len(headers)  # every workbook has its own column structure


def test_sources_are_linked_into_one_project_view(steps):
    link, view, dash = steps[7], steps[8], steps[9]
    assert link['diagnostics'] == 0 and link['m101_io'] == ['DI-101', 'DI-102']
    assert view['records'] == {'Task': 7, 'Document': 3, 'Material': 3, 'IOPoint': 4, 'Equipment': 3}
    assert view['sources_available'] == 4 and view['conflicts'] == 0
    assert dash['available'] and dash['tasks'] == 7


def test_changes_become_events_risks_and_internal_notifications(steps):
    rev, eta, notes = steps[10], steps[11], steps[12]
    assert rev['events'] == ['DOCUMENT_REVISION_APPROVED E-001'] and rev['outcomes']['Rejestr dokumentacji'] == 'NEW'
    # Sprint 06 / C09: the delivery change also yields one consolidated risk event for the assembly task
    assert eta['events'] == ['MATERIAL_ETA_CHANGED 004712', 'TASK_READINESS_CHANGED D-AS-01']
    assert 'ASSEMBLY: TASK_READINESS_CHANGED' in eta['notifications']
    assert 'ASSEMBLY: MATERIAL_ETA_CHANGED' in eta['notifications']  # impacted task's department from the schedule
    assert steps[8]['readiness_assembly'] == 'WAITING' and eta['readiness_assembly'] == 'AT_RISK'
    assert len(notes['planned']) >= 3 and notes['sent'] == 0


def test_source_failure_is_isolated_and_recovery_creates_no_duplicates(steps):
    down, up, again = steps[13], steps[14], steps[15]
    assert down['outcomes']['Lista I/O'] == 'FAILED (SOURCE_UNAVAILABLE)'
    assert all(v == 'UNCHANGED' for k, v in down['outcomes'].items() if k != 'Lista I/O')
    assert down['io_points'] == 0 and down['documents'] == 3 and down['unavailable_diagnostics'] > 0
    assert up['events'] == ['SOURCE_RECOVERED DEMO-D:io-list']
    assert again['new_events'] == 0 and set(again['outcomes'].values()) == {'UNCHANGED'}


def test_markdown_report_lists_every_step(steps):
    text = demo_d.markdown(steps)
    assert text.count('\n## ') == 16 and 'PLANNED' in text


def test_web_demo_shows_demo_d_next_to_existing_projects(tmp_path):
    ws = prepare_demo(tmp_path, password=PASSWORD, include_demo_d=True)
    pm = make_client(ws)
    assert login(pm, 'kierownik').status_code == 303
    for url in ('/p/DEMO-D/dashboard', '/p/DEMO-D/documents', '/p/DEMO-C/dashboard', '/p/DEMO-A/dashboard'):
        assert pm.get(url).status_code == 200, url
    assert 'E-001' in pm.get('/p/DEMO-D/documents').text
    cards = pm.get('/p/DEMO-D/cards').text
    assert 'M-101' in cards and 'DI-102' in cards and '000731' in cards
    admin = make_client(ws)
    login(admin, 'admin')
    page = admin.get('/admin/sources?project=DEMO-D').text
    assert page.count('Dane aktualne') == 5 and 'Lista materiałowa' in page
