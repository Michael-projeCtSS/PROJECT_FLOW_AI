"""Sprint 09 / ETAP J: the assistant answers the everyday engineering questions on the SAME authorised context (the
record rule — A06: the relation exception exists on device cards only), with evidence for every record, inferences named as such, no paid model and no
sending; contextual questions are offered on the documents, devices and tasks screens."""
import copy
import html
import re

from project_flow import demo_d, uat_project
from test_uat import PID, plant  # noqa: F401


def ask(plant, user, question):
    page = plant['users'][user].post(f'/p/{PID}/assistant', {'question': question}, follow_redirects=True).text
    assert 'Odpowiedź odrzucona' not in page, (user, question)
    block = page.split('<div class="pf-chat" id="last">', 1)[1].split('<div class="pf-chat"', 1)[0]  # Sprint 12: the newest answer is first
    text = html.unescape(re.sub(r'<[^>]+>', ' ', block))
    return re.sub(r'\s+', ' ', text.split(question, 1)[1])


def test_devices_without_signals_respect_the_scope(plant):
    spec = copy.deepcopy(uat_project.WORKBOOKS['devices'])
    spec['rows'].append(['XV-1401', 'Zawór odcinający (nowy)', 'S11', 'SN-777'])
    demo_d.write(plant['lay'].root, spec)
    plant['admin'].post(f'/admin/projects/{PID}/refresh', {}, page_url=f'/admin/sources?project={PID}')
    pm = ask(plant, 'uat-kierownik', 'Jakie urządzenia nie mają przypisanych sygnałów?')
    assert 'XV-1401' in pm and 'M-1101' not in pm and 'wniosek systemu' in pm
    for user in ('uat-akpia', 'uat-automatyk'):  # each owns ONE of the two lists: an honest "cannot tell" (record rule, A06)
        answer = ask(plant, user, 'Jakie urządzenia nie mają przypisanych sygnałów?')
        assert 'nie da się stwierdzić' in answer and 'XV-1401' not in answer, user


def test_open_fat_sat_tests_own_and_shared(plant):
    co = ask(plant, 'uat-rozruch', 'Które testy FAT/SAT są jeszcze otwarte?')
    assert 'Otwarte testy FAT/SAT (3 z 3)' in co and 'Nieprzeprowadzony' in co
    auto = ask(plant, 'uat-automatyk', 'Które testy FAT/SAT są jeszcze otwarte?')
    assert 'T-FAT-01' not in auto and 'widoku FAT/SAT' in auto  # the assistant keeps the record rule (A06)


def test_plc_start_blockers_materials_weekly_and_today(plant):
    plc = ask(plant, 'uat-automatyk', 'Co blokuje rozpoczęcie programowania PLC?')
    assert 'ZK-AU-01' in plc and 'czeka na' in plc
    mat = ask(plant, 'uat-kierownik', 'Jakie materiały mogą opóźnić montaż?')
    assert 'intencja: materials' in mat  # routed to the material risks (none at this point of the plant: an honest 'nie znaleziono')
    week = ask(plant, 'uat-kierownik', 'Przygotuj podsumowanie tygodnia dla kierownika.')
    assert 'Podsumowanie tygodnia' in week and 'nic nie zostanie wysłane' in week and 'ZM-002' in week
    today = ask(plant, 'uat-montaz', 'Co mam dzisiaj do zrobienia?')
    assert 'intencja: today' in today


def test_documentation_changes_since_yesterday(plant):
    uat_project.write_files(plant['lay'].root, electrical_done=True, doc_revision='B')
    plant['admin'].post(f'/admin/projects/{PID}/refresh', {}, page_url=f'/admin/sources?project={PID}')
    pm = ask(plant, 'uat-kierownik', 'Co zmieniło się w dokumentacji od wczoraj?')
    assert 'E-101' in pm and 'Zmiany w dokumentacji od' in pm


def test_contextual_questions_on_screens_and_prefill(plant):
    docs = plant['users']['uat-automatyk'].get(f'/p/{PID}/documents').text
    assert 'value="Na jakie dokumenty czekam?"' in docs and 'class="ws-ask chips"' in docs
    cards = plant['users']['uat-akpia'].get(f'/p/{PID}/cards').text
    assert 'Zapytaj o urządzenie' in cards and 'Urządzenia i I/O' in cards
    tasks = plant['users']['uat-automatyk'].get(f'/p/{PID}/my-tasks').text
    assert 'value="Co blokuje rozpoczęcie programowania PLC?"' in tasks
    page = plant['users']['uat-akpia'].get(f'/p/{PID}/assistant?q=Co+wiadomo+o+urz%C4%85dzeniu+PT-1201%3F').text
    assert 'value="Co wiadomo o urządzeniu PT-1201?"' in page
    answer = ask(plant, 'uat-akpia', 'Co wiadomo o urządzeniu PT-1201?')
    assert 'PT-1201' in answer and 'AI-1201' not in answer  # the signal is Automatyka's record: only on the device card
