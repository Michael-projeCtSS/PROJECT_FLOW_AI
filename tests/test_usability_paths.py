"""Sprint 11 / §13: simulated usability paths on the management demo (DEMO-F) — every step is a link or form that must be
present on the page the user is on, so the number of clicks is measured, not assumed. These are scripted scenarios
(no real users); the results and the comparison with Beta 1 are in SPRINT_11_REPORT.md.

Budget: a typical operation takes at most 3 clicks after logging in (typing and safety confirmations not counted)."""
import html
import re
import time

import pytest
from fastapi.testclient import TestClient

from project_flow import demo_f, ops
from project_flow.web.app import WebConfig, create_app

PID = demo_f.PROJECT


@pytest.fixture(scope='module')
def app(tmp_path_factory):
    home = tmp_path_factory.mktemp('usability') / 'ProjectFlowAI-Demo'
    demo_f.prepare_home(home)
    lay, _ = ops.prepare(home, 'LOCAL')
    return create_app(WebConfig(data_db=lay.data_db, auth_db=lay.auth_db, root=lay.root, clock=lambda: demo_f.NOW, demo=True, mode='DEMO',
                                home=lay.home, demo_accounts=demo_f.accounts()))


class User:
    def __init__(self, app, username):
        self.c = TestClient(app, base_url='http://127.0.0.1')
        token = re.search(r'name="csrf" value="([^"]+)"', self.c.get('/login').text).group(1)
        r = self.c.post('/login', data={'csrf': token, 'username': username, 'password': demo_f.accounts()[username]})
        assert r.status_code == 200 and r.url.path == '/home'  # after login: the Pulpit, no extra click
        self.page, self.url, self.clicks, self.seconds = r.text, '/home', 0, 0.0

    def see(self, text: str) -> None:
        assert text in html.unescape(re.sub(r'<[^>]+>', ' ', self.page)), (self.url, text)

    def click(self, href_pattern: str) -> None:
        """Follow a link that is on the current page (regex on href)."""
        hrefs = [html.unescape(h) for h in re.findall(r'href="([^"]+)"', self.page)]
        target = next((h for h in hrefs if re.search(href_pattern, h)), None)
        assert target, (self.url, href_pattern)
        started = time.perf_counter()
        r = self.c.get(target)
        self.seconds += time.perf_counter() - started
        assert r.status_code == 200, (target, r.status_code)
        self.page, self.url, self.clicks = r.text, target, self.clicks + 1


RESULTS: dict[str, tuple[int, float]] = {}


def done(name: str, u: User, budget: int = 3) -> None:
    assert u.clicks <= budget, (name, u.clicks)
    RESULTS[name] = (u.clicks, u.seconds)


def test_new_engineer_paths(app):
    u = User(app, 'f-automatyk')
    u.see('Co mam zrobić?')
    u.see('LT-1')  # the additional task assigned by the manager is on the first screen
    done('inżynier: znaleźć swoje zadania', u, 0)
    u.click(r'^/tasks$')
    u.see('P1-AU-01')
    done('inżynier: lista wszystkich swoich zadań', u, 1)
    u = User(app, 'f-automatyk')
    u.see('Co mnie blokuje?')
    u.see('P1-AU-01')  # programming waits for the electrical drawings and the instrument cards — with the reason
    u.click(r'/impact\?kind=task&key=P1-AU-01')
    u.see('Bezpośrednio zależne')
    done('inżynier: sprawdzić blokadę i jej wpływ', u, 1)
    u = User(app, 'f-automatyk')
    u.click(rf'^/p/{PID}/dashboard$')  # "Twoje projekty" on the Pulpit
    done('inżynier: znaleźć projekt', u, 1)
    u = User(app, 'f-automatyk')
    u.click(rf'^/p/{PID}/documents$')
    u.see('A-301')  # own documentation (other departments' documents only after a handoff)
    done('inżynier: otworzyć dokumentację', u, 1)
    u = User(app, 'f-automatyk')
    token = re.search(r'name="csrf" value="([^"]+)"', u.page).group(1)
    r = u.c.post('/tasks/new', data={'csrf': token, 'title': 'Sprawdzić adresy Profinet wyspy IO-01', 'project': PID, 'assignee': 'f-automatyk', 'next': '/home'})
    assert r.status_code == 200 and 'Dodano zadanie' in r.text  # one click: "Dodaj" (typing not counted)
    u.clicks += 1
    done('inżynier: utworzyć zadanie dodatkowe', u, 1)
    u = User(app, 'f-automatyk')
    u.click(rf'^/p/{PID}/schedule$')
    u.see('Harmonogram')
    done('inżynier: sprawdzić harmonogram', u, 1)
    u = User(app, 'f-automatyk')
    u.click(r'^/help$')
    u.click(r'^/help/read-schedule$')
    done('inżynier: znaleźć pomoc', u, 2)


def test_manager_paths(app):
    u = User(app, 'f-kierownik')
    u.click(r'^/projects$')
    u.see(PID)
    done('kierownik: przegląd projektów', u, 1)
    u = User(app, 'f-kierownik')
    u.see('Zagrożenia w kierowanych projektach')
    u.see('009101')  # the late VFD delivery is on the first screen
    u.click(r'/impact\?kind=material&key=009101')
    u.see('Lider: Montaż')  # who is responsible downstream
    done('kierownik: zagrożenie i osoba odpowiedzialna', u, 1)
    u.click(rf'^/p/{PID}/flow\?view=impact')
    u.see('Wpływ opóźnienia')
    done('kierownik: przejście do zależności', u, 2)
    u.click(rf'^/p/{PID}/schedule$')
    u.see('Ścieżka krytyczna: 3 zadania')
    done('kierownik: sprawdzić Gantta', u, 3)
    u = User(app, 'f-kierownik')
    u.click(r'^/stats$')
    u.click(r'^/stats/records\?.*metric=at_risk')
    u.see(PID)
    done('kierownik: analiza statystyk (do rekordów)', u, 2)


def test_paths_summary_is_within_budget():
    assert RESULTS and all(clicks <= 3 for clicks, _ in RESULTS.values())
    for name, (clicks, seconds) in sorted(RESULTS.items()):
        print(f'{name}: {clicks} klik., {seconds * 1000:.0f} ms odpowiedzi serwera')
