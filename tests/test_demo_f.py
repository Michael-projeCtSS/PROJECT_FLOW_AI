"""Sprint 09 / ETAP K: DEMO-F — an industrial automation project through the web forms, synthetic data, nothing sent,
reproducible report (CI compares docs/examples/DEMO-F.md)."""
from project_flow import demo_f


def test_demo_f_engineering_scenario(tmp_path):
    steps = {s['step']: s for s in demo_f.run(tmp_path)}
    assert len(steps) == 11
    assert steps[1]['utworzono'] is True and len(steps[1]['role']) == 7
    assert all(set(levels.values()) <= {'pewne', 'prawdopodobne', 'z zatwierdzonego mapowania'} for levels in steps[2]['propozycje'].values())
    assert len(steps[2]['propozycje']) == 6 and steps[2]['źródła_aktualne'] >= 7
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


def test_demo_f_report_is_reproducible(tmp_path):
    first = demo_f.markdown(demo_f.run(tmp_path / 'a'))
    assert first == demo_f.markdown(demo_f.run(tmp_path / 'b'))
    assert 'Hasło' not in first and demo_f.ADMIN_PASSWORD not in first and demo_f.USER_PASSWORD not in first
