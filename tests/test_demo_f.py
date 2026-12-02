"""Sprint 09 / ETAP K: DEMO-F — an industrial automation project through the web forms, synthetic data, nothing sent,
reproducible report (CI compares docs/examples/DEMO-F.md)."""
from project_flow import demo_f


def test_demo_f_engineering_scenario(tmp_path):
    steps = {s['step']: s for s in demo_f.run(tmp_path)}
    assert len(steps) == 15  # Sprint 11: + Gantt, delay impact, statistics, engineer's Pulpit
    assert steps[1]['utworzono'] is True and len(steps[1]['role']) == 7
    assert all(set(levels.values()) <= {'pewne', 'prawdopodobne', 'z zatwierdzonego mapowania'} for levels in steps[2]['propozycje'].values())
    assert len(steps[2]['propozycje']) == 7 and steps[2]['źródła_aktualne'] >= 8  # + the Excel schedule (plan dates)
    assert any('E-102' in line and 'A → B' in line for line in steps[3]['asystent'])
    assert steps[4]['zmiany'] == ['AI-2011', 'AI-2012']
    assert steps[5] == {**steps[5], 'zakupy_dostawy_zagrożone': True, 'gotowość_montażu': 'AT_RISK', 'montaż_dostępność_materiałów': True}
    assert steps[6]['klucz'].startswith('LT-') and steps[6]['na_pulpicie_automatyka'] and not steps[6]['w_harmonogramie']
    assert 'wymaga decyzji (status PROPOSED w rejestrze)' in steps[7]['wpływ']
    assert steps[8] == {**steps[8], 'zaliczone': '1/5', 'niezaliczone': 1, 'uwaga_ze_źródła': True}
    assert any('P1-AU-01' in x for x in steps[9]['automatyk_plc']) and any('Niezaliczony' in x for x in steps[9]['rozruch_testy'])
    assert any('zadanie w aplikacji' in x for x in steps[9]['automatyk_dzisiaj'])
    assert steps[10]['sprawa'].startswith('AC-') and steps[10]['tylko_fakty_publiczne'] and steps[10]['przycisk_wysyłki'] is False
    assert 'Zadania dodatkowe (aplikacja)' in steps[11]['sekcje_raportu'] and steps[11]['podsumowanie'][0].startswith('Podsumowanie tygodnia')
    assert steps[12]['paski'] == 7 and steps[12]['zależności'] == 6 and steps[12]['zagrożone'] == ['P1-AS-01']
    assert steps[12]['zakończone_po_aktualizacji'] == ['P1-EL-01'] and steps[12]['dostawa_009101'] == '2026-12-14'  # follows the source updates of steps 3 and 5
    assert steps[1]['status_projektu'] == 'ACTIVE'
    assert steps[12]['ścieżka_krytyczna'] == ['P1-AK-01', 'P1-AU-01', 'P1-CO-01']  # dated CPM: instrument cards -> PLC -> commissioning, no slack
    assert steps[13]['bezpośrednio'] and steps[13]['dalsze_etapy'] and steps[13]['porównanie_dat'] == ['ETA 2026-12-14 jest 4 dni po terminie zadania P1-AS-01']
    assert steps[14]['wskaźniki']['Projekty w realizacji'] == 1 and steps[14]['wskaźniki']['Projekty planowane'] == 0
    assert steps[14]['zaległe_w_czasie'] is False  # one business day of data: no fake trend
    assert len(steps[15]['sekcje']) == 3 and steps[15]['zadanie_dodatkowe']


def test_demo_f_report_is_reproducible(tmp_path):
    first = demo_f.markdown(demo_f.run(tmp_path / 'a'))
    assert first == demo_f.markdown(demo_f.run(tmp_path / 'b'))
    assert 'Hasło' not in first and demo_f.ADMIN_PASSWORD not in first and demo_f.USER_PASSWORD not in first
