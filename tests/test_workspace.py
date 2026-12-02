"""Sprint 09 (stages B, C, F, G): engineering workspace on the synthetic 7-role plant ZK-L3, through HTTP.

- every role has its own dashboard panels, every panel item and every menu link leads to a page that opens (no dead
  links, no empty "Wkrótce" section, no stale notes);
- nothing outside the role's ACL projection (plus the PF-006 shared card fields) appears on its workspace pages;
- FAT/SAT view: five states + verbatim unrecognised text, filters, search, links to cards and documents;
- change register: source facts vs system inference, "reviewed" marker (CSRF, project-local redirect);
- data sources view: name, owner, read state, business freshness, records in scope.
"""
import html
import re
from datetime import datetime, timezone

import pytest

from project_flow import acl, connect, control, store, uat_project, workspace
from project_flow.web import auth
from test_uat import PID, plant  # noqa: F401

ROLE_TITLES = {
    'uat-kierownik': ('Wymaga reakcji', 'Decyzje do podjęcia', 'Blokady między działami', 'Braki materiałowe', 'Aktualność danych',
                      'Korespondencja wymagająca reakcji'),
    'uat-automatyk': ('Moje zadania', 'Przekazania do potwierdzenia', 'Oczekująca dokumentacja elektryczna', 'Zmiany w liście I/O',
                      'Brakujące urządzenia', 'Gotowość do rozpoczęcia programowania', 'Zmiany wymagające reakcji', 'Testy FAT/SAT'),
    'uat-elektryk': ('Moje zadania', 'Dokumentacja i rewizje', 'Oczekujące przekazania', 'Brakujące informacje i blokady', 'Zmiany urządzeń',
                     'Zadania zależne od Twojej pracy'),
    'uat-akpia': ('Moje zadania', 'Aparatura i urządzenia', 'Braki danych technicznych', 'Dokumentacja i rewizje'),
    'uat-zakupy': ('Materiały do zamówienia', 'Opóźnione dostawy', 'Braki materiałowe', 'Dostawy zagrożone — wpływ na zadania'),
    'uat-montaz': ('Zadania gotowe do realizacji', 'Zadania zablokowane lub zagrożone', 'Brakujące lub niepotwierdzone dokumenty',
                   'Aktualna dokumentacja', 'Dostępność materiałów', 'Informacje o zmianach'),
    'uat-rozruch': ('Gotowość urządzeń', 'Zadania uruchomieniowe', 'Testy FAT/SAT', 'Otwarte niezgodności ze źródeł',
                    'Dokumentacja potrzebna do uruchomienia'),
}
VIEWS = ('dashboard', 'my-tasks', 'documents', 'materials', 'cards', 'tests', 'changes', 'data-sources', 'project', 'flow')


def get(plant, user, url):
    r = plant['users'][user].get(url)
    assert r.status_code == 200, (user, url, r.status_code)
    return r.text


def model(plant, role):
    lay = plant['lay']
    a, d = auth.connect(lay.auth_db), store.connect(lay.data_db)
    try:
        entry = next(e for e in control.registry(a) if e['project_id'] == PID)
        moment = store.utc_stamp(datetime.now(timezone.utc))
        ps = connect.project_state(d, entry, moment)
        scope = acl.scope_for(entry, role)
        cards = connect.device_cards(d, a, entry, moment, scope=scope, ps=ps)['cards']
        return ps['state'], scope, cards
    finally:
        a.close()
        d.close()


@pytest.mark.parametrize('user', sorted(ROLE_TITLES))
def test_each_role_has_its_own_panels_and_every_item_leads_somewhere(plant, user):
    page = get(plant, user, f'/p/{PID}/dashboard')
    for title in ROLE_TITLES[user]:
        assert title in page, (user, title)
    assert 'zostanie udostępnione w P05' not in page and 'Wkrótce' not in page and 'Dzień dobry' not in page
    panel_links = set(re.findall(r'<div class="title"><a href="([^"]+)"', page)) | set(re.findall(r'class="faint" href="(/[^"]+)"', page))
    assert panel_links, user
    for href in panel_links:
        path = html.unescape(href).split('#', 1)[0]
        assert plant['users'][user].get(path).status_code == 200, (user, href)


@pytest.mark.parametrize('user', sorted(ROLE_TITLES))
def test_menu_has_no_dead_links_and_admin_section_only_for_admins(plant, user):
    page = get(plant, user, f'/p/{PID}/dashboard')
    sidebar = page.split('<aside class="sidebar"', 1)[1].split('</aside>', 1)[0]
    tabs = page.split('<nav class="ptabs"', 1)[1].split('</nav>', 1)[0]
    links = re.findall(r'<a (?:class="[^"]*" )?href="(/[^"]+)"', sidebar) + re.findall(r'href="(/p/[^"]+)"', tabs)
    for label in ('Pulpit', 'Projekty', 'Moje zadania', 'Informacje', 'Pomoc'):  # Sprint 11: the main menu
        assert f'<span class="label">{label}</span>' in sidebar, (user, label)
    assert ('<span class="label">Statystyki</span>' in sidebar) == (user == 'uat-kierownik')
    assert len(re.findall(r'<span class="label">', sidebar)) <= 8  # a few natural categories (+ the current project, collapse)
    for label in ('Przegląd', 'Harmonogram', 'Zadania', 'Dokumentacja', 'Materiały', 'Urządzenia', 'FAT/SAT', 'Zmiany', 'Powiązania', 'Więcej'):
        assert f'>{label}' in tabs, (user, label)
    assert 'Administracja' not in sidebar and '/admin/users' not in sidebar
    assert ('/mail-center' in get(plant, user, '/info')) == (user == 'uat-kierownik')
    assert 'class="skip-link" href="#content"' in page
    for href in links:
        assert plant['users'][user].get(href).status_code == 200, (user, href)


def test_admin_menu_is_grouped_and_every_link_opens(plant):
    page = plant['admin'].get('/admin').text
    sidebar = page.split('<aside class="sidebar"', 1)[1].split('</aside>', 1)[0]
    for group in ('Ludzie i dostęp', 'Projekty i dane', 'Automatyzacja', 'System'):
        assert f'<summary class="nav-label">{group}</summary>' in sidebar
    for href in re.findall(r'<a href="(/admin[^"]*)"', sidebar):
        assert plant['admin'].get(href).status_code == 200, href


def distinctive_hidden(state, scope, cards):
    """Identifiers of records the scope may not see, not shared through its cards and not repeated in a visible field."""
    view = acl.filter_state(state, scope)
    shared = set()
    for card in cards:
        shared |= {card['key'], *[m['record_key'] for m in card['meta'].values()]}
        for link in card['links'].values():
            shared |= {m['key'] for m in link['matches']}
            shared |= {str(v) for m in link['matches'] for v in m.values()}
        shared |= {str(v) for r in card['records'].values() for v in r.values()}
    seen_values = {str(v) for f in view.values() for v in f.values()} | {k for _, k in view}
    return {key for (kind, key) in state if kind in ('Task', 'Material', 'Change', 'Commissioning', 'Document', 'Equipment', 'IOPoint')
            and (kind, key) not in view and key not in shared and key not in seen_values}


@pytest.mark.parametrize('user', [u for u in sorted(uat_project.USERS) if u != 'uat-kierownik'])
def test_workspace_pages_show_nothing_outside_the_acl_projection(plant, user):
    role = uat_project.USERS[user][2]
    state, scope, cards = model(plant, role)
    hidden = distinctive_hidden(state, scope, cards)
    assert hidden, user  # the plant has records of other departments for every role
    for view in ('dashboard', 'materials', 'tests', 'changes', 'data-sources'):
        text = html.unescape(get(plant, user, f'/p/{PID}/{view}'))
        leaked = sorted(k for k in hidden if re.search(rf'(?<![\w-]){re.escape(k)}(?![\w-])', text))
        assert not leaked, (user, view, leaked)


def test_test_state_classification_is_deterministic_and_never_guesses():
    assert workspace.test_state('Zaliczony') == workspace.test_state(' passed ') == 'PASSED'
    assert workspace.test_state('NOK') == workspace.test_state('negatywny.') == 'FAILED'
    assert workspace.test_state('wstrzymany') == 'BLOCKED'
    assert workspace.test_state('oczekuje') == workspace.test_state('Planned') == 'NOT_RUN'
    assert workspace.test_state('') == workspace.test_state(None) == 'NO_DATA'
    assert workspace.test_state('prawie ok') == workspace.test_state('done') == 'UNRECOGNISED'


def test_fat_sat_view_filters_search_and_links(plant):
    page = get(plant, 'uat-rozruch', f'/p/{PID}/tests')
    for tid in ('T-FAT-01', 'T-FAT-02', 'T-SAT-01'):
        assert f'id="test-{tid}"' in page
    assert 'Nieprzeprowadzony' in page and 'w źródle: „oczekuje”' in page and f'/p/{PID}/cards#card-M-1101' in page
    fat = get(plant, 'uat-rozruch', f'/p/{PID}/tests?type=FAT')
    assert 'id="test-T-FAT-01"' in fat and 'id="test-T-SAT-01"' not in fat
    dev = get(plant, 'uat-rozruch', f'/p/{PID}/tests?device=PT-1201')
    assert re.findall(r'id="test-([^"]+)"', dev) == ['T-FAT-02']
    search = get(plant, 'uat-rozruch', f'/p/{PID}/tests?q=sat-01')
    assert re.findall(r'id="test-([^"]+)"', search) == ['T-SAT-01']
    passed = get(plant, 'uat-rozruch', f'/p/{PID}/tests?status=PASSED')
    assert 'id="test-' not in passed and 'Brak testów dla wybranych filtrów' in passed
    # automation sees the tests of its devices through the configured relation, with shared fields only
    auto = get(plant, 'uat-automatyk', f'/p/{PID}/tests')
    assert 'id="test-T-FAT-01"' in auto and 'udostępniony przez relację' in auto
    assert f'/p/{PID}/documents#doc-E-101' in auto  # documentation through the device's I/O signals


def test_menu_shows_fat_sat_only_when_the_project_has_a_test_list(plant):
    from project_flow.web.app import project_nav
    assert 'tests' in [k for k, _, _ in project_nav({'extra_sources': [{'type': 'Commissioning'}]})]
    assert 'tests' not in [k for k, _, _ in project_nav({'extra_sources': [{'type': 'Documents'}]})]
    assert 'cards' not in [k for k, _, _ in project_nav({})]


def test_change_register_separates_facts_from_inference_and_review_marker(plant):
    pm = plant['users']['uat-kierownik']
    page = get(plant, 'uat-kierownik', f'/p/{PID}/changes')
    assert 'id="chg-ZM-001"' in page and 'id="chg-ZM-002"' in page
    assert 'Wpływ (wniosek systemu)' in page and 'wymaga decyzji (status PROPOSED w rejestrze)' in page
    assert f'/p/{PID}/cards#card-M-1101' in page and f'/p/{PID}/project#task-ZK-AS-01' in page
    token = re.search(r'name="csrf" value="([^"]+)"', page).group(1)
    assert pm.c.post(f'/p/{PID}/seen', data={'next': f'/p/{PID}/changes'}).status_code == 403  # no CSRF token
    r = pm.c.post(f'/p/{PID}/seen', data={'csrf': token, 'next': 'https://example.com/'}, follow_redirects=False)
    assert r.status_code == 303 and r.headers['location'] == f'/p/{PID}/dashboard'  # never an outside redirect
    r = pm.c.post(f'/p/{PID}/seen', data={'csrf': token, 'next': f'/p/{PID}/changes'}, follow_redirects=False)
    assert r.headers['location'] == f'/p/{PID}/changes'
    after = get(plant, 'uat-kierownik', f'/p/{PID}/changes')
    assert '0 nowych zdarzeń od ostatniego przeglądu' in after
    dash = get(plant, 'uat-kierownik', f'/p/{PID}/dashboard')
    assert 'Nowe od ostatniego przeglądu' in dash and 'Nic nowego od ostatniego przeglądu.' in dash
    # department view: only changes in its scope (automation: ZM-001 via its device card, not as its own record)
    auto = get(plant, 'uat-automatyk', f'/p/{PID}/changes')
    assert 'id="chg-ZM-001"' in auto and 'udostępniona przez relację urządzenia' in auto


def test_data_sources_view_names_owners_and_counts_in_scope(plant):
    page = get(plant, 'uat-kierownik', f'/p/{PID}/data-sources')
    for spec in uat_project.WORKBOOKS.values():
        assert spec['name'] in page and spec['owner'] in page
    assert 'ZK-L3:io-list' not in re.sub(r'<[^>]+>', ' ', page)  # visible text: human names (the identifier only as a tooltip)
    auto = get(plant, 'uat-automatyk', f'/p/{PID}/data-sources')
    counts = dict(re.findall(r'<strong>([^<]+)</strong><span>[^<]*</span></div>.*?<td class="hide-sm">(\d+)</td><td class="hide-sm">\d+</td>', auto, re.S))
    assert counts['Lista I/O'] == '5' and counts['Lista materiałowa'] == '0'  # records in the automation scope only


def test_materials_view_filters_and_marks_inference(plant):
    page = get(plant, 'uat-zakupy', f'/p/{PID}/materials')
    assert 'id="mat-007101"' in page and 'Wpływ (wniosek systemu)' in page
    only = get(plant, 'uat-zakupy', f'/p/{PID}/materials?status=DELIVERED')
    assert re.findall(r'id="mat-([^"]+)"', only) == ['007102']
