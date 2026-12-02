"""Sprint 08 / ETAP H: DEMO-E pilot (12 steps) and negative scenarios (8) — outcomes, nothing sent, reproducible report."""
from project_flow import demo_e


def test_demo_e_pilot_and_negative_scenarios(tmp_path):
    steps, negative = demo_e.run(tmp_path)
    s = {x['step']: x for x in steps}
    n = {x['step']: x for x in negative}
    assert len(steps) == 12 and len(negative) == 8
    assert s[1]['tryb'] == 'LOCAL' and s[1]['kreator_zamknięty'] is True
    assert s[3]['graph'] == 'poświadczenia poprawne' and s[3]['dostęp_sharepoint'] == 'dostęp do źródła zweryfikowany'
    assert set(s[3]['odczyty'].values()) == {'UNCHANGED'} and s[4]['wynik'] == 'OK' and s[5]['gotowość_montażu'] == 'AT_RISK'
    assert s[6]['dostawca'] == 'anthropic' and s[6]['odpowiedź'][0].startswith('Fakt (zweryfikowany)')
    assert s[7]['zaufanie_nadawcy'] == 'VERIFIED' and s[7]['przypisanie'] == ['DEMO-D', 'AUTO'] and s[9]['stan'] == 'APPROVED'
    assert s[10] == {**s[10], 'powiadomienia_wysłane': 0, 'send_enabled': False, 'metody_graph': ['GET'], 'zapytania_wysyłki': 0}
    assert s[12]['zgodny_z_kopią'] is True and s[12]['konto_po_kopii_istnieje'] is False and s[12]['sesje_unieważnione'] >= 1
    assert s[12]['po_restarcie'] == {'odświeżenie': 'OK', 'nowe_wiadomości': 0}
    assert n[1]['odczyt'] == 'FAILED (ACCESS_DENIED)' and n[1]['integration_center'] == 'brak uprawnień' and n[1]['model_projektu'] != 'FULL'
    assert n[2]['dostawca'] == n[3]['dostawca'] == 'deterministic-fallback' and 'budżet' in n[3]['oznaczenie']
    assert n[4]['przypisanie'] == 'UNAUTHORIZED_SENDER' and n[4]['szkic'].startswith('odmowa')
    assert 'DOCUMENT_REVISION_APPROVED E-001' in n[5]['zdarzenia']
    assert n[6] == {**n[6], 'odzyskane': 1, 'przebieg': 'ABANDONED', 'kolejny_przebieg': 'OK'}
    assert 'już działa' in n[7]['druga_instancja']
    assert n[8] == {**n[8], 'dziennik_po_awarii': True, 'dokończone_przy_starcie': True, 'stan_zgodny_z_kopią': True}
