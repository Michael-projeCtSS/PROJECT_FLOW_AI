"""PF-006 (CT-01): device cards apply the shared ACL record by record, with provenance and source conflicts made explicit.

The synthetic plant ZK-L3 (built through the web forms by the UAT fixture) has device, I/O, FAT/SAT and change sources
owned by four departments and joined by three relations. A department sees a card only when one of its records is on
it; records of other departments keep only acl.RELATION_FIELDS (no serial numbers, no task links); the manager sees the
full card. A record whose key is also delivered by a higher-priority source says which source the model uses.
"""
import html
from datetime import datetime, timezone

from project_flow import acl, connect, control, store, uat_project
from project_flow.core import Snapshot
from project_flow.web import auth
from test_connect import ADMIN, EQ_CFG, IO_CFG, NOW, PID as CONN_PID, do_import, env, eq_file, io_file  # noqa: F401
from test_uat import PID, page, plant  # noqa: F401  (module fixture: the UAT plant)

SERIALS = {'M-1101': 'SN-000731', 'PT-1201': 'SN-104455', 'TT-1202': 'SN-104456', 'FV-1301': 'SN-010455'}


def cards_for(plant, username):
    """The cards payload for the user's role, the authoritative state and the scope — as the cards request sees them."""
    ctl, data = auth.connect(plant['lay'].auth_db), store.connect(plant['lay'].data_db)
    try:
        entry = next(e for e in control.registry(ctl) if e['project_id'] == PID)
        scope = acl.scope_for(entry, uat_project.USERS[username][2])
        moment = store.utc_stamp(datetime.now(timezone.utc))
        state = connect.project_state(data, entry, moment)['state']
        return connect.device_cards(data, ctl, entry, moment, scope=scope), state, scope
    finally:
        ctl.close()
        data.close()


def every_record(card):
    for sid, fields in card['records'].items():
        yield card['meta'][sid], fields
    for link in card['links'].values():
        for m in link['matches']:
            yield {**link['meta'][m['key']], 'kind': link['kind'], 'record_key': m['key'], 'join_field': link['field']}, \
                {f: v for f, v in m.items() if f != 'key'}


def test_every_card_record_follows_the_shared_rule_for_every_department(plant):
    full, _, _ = cards_for(plant, 'uat-kierownik')
    assert {c['key'] for c in full['cards']} >= set(SERIALS) and full['diagnostics'] is not None
    for username in uat_project.USERS:
        if username == 'uat-kierownik':
            continue
        view, state, scope = cards_for(plant, username)
        text = html.unescape(page(plant, username, 'cards'))
        for card in view['cards']:
            own = [meta for meta, fields in every_record(card) if not meta['shared']]
            assert own, (username, card['key'])  # a card is shown only because of the department's own record
            for meta, fields in every_record(card):
                visible = acl.visible_record(state, meta['kind'], meta['record_key'], fields, scope)
                assert visible == (not meta['shared']), (username, card['key'], meta)
                if meta['shared']:
                    assert set(fields) <= set(acl.RELATION_FIELDS.get(meta['kind'], ())) | {meta['join_field']}, (username, meta)
        shown = {c['key'] for c in view['cards']}
        for key, serial in SERIALS.items():
            if key not in shown:
                assert serial not in text, (username, key)
        assert view['diagnostics'] == []


def test_cross_department_records_keep_only_relation_fields(plant):
    rozruch = html.unescape(page(plant, 'uat-rozruch', 'cards'))
    assert 'T-FAT-01' in rozruch and 'T-SAT-01' in rozruch  # UAT: FAT/SAT context of the device stays
    assert 'Silnik przenośnika sprężarek' in rozruch and 'pola współdzielone przez relację' in rozruch
    assert not any(serial in rozruch for serial in SERIALS.values())  # serial numbers belong to AKPiA only
    akpia = html.unescape(page(plant, 'uat-akpia', 'cards'))
    assert 'PT-1201' in akpia and 'AI-1201' in akpia and SERIALS['PT-1201'] in akpia  # own devices: full record; I/O shared
    assert 'S11' in akpia  # cabinet of the linked I/O signal is a relation field
    zakupy = html.unescape(page(plant, 'uat-zakupy', 'cards'))  # the change ZM-001 affects a task linked to purchasing
    assert 'ZM-001' in zakupy and 'PT-1201' not in zakupy and 'AI-1201' not in zakupy
    assert not any(serial in zakupy for serial in SERIALS.values())
    kierownik = html.unescape(page(plant, 'uat-kierownik', 'cards'))
    assert all(serial in kierownik for serial in SERIALS.values()) and 'pola współdzielone' not in kierownik


def test_card_payload_has_no_task_links_outside_the_scope(plant):
    for username in ('uat-rozruch', 'uat-akpia', 'uat-elektryk'):
        view, state, scope = cards_for(plant, username)
        tasks = acl.visible_tasks(state, scope)
        for card in view['cards']:
            for meta, fields in every_record(card):
                for t in (fields.get('affected_task_ids') or '').split(','):
                    assert not t.strip() or t.strip() in tasks, (username, meta)
                assert not fields.get('task_id') or fields['task_id'] in tasks, (username, meta)


def test_conflicting_sources_are_labelled_with_the_source_the_model_uses(env):
    winner = connect.add_source(env['ctl'], ADMIN, env['root'], CONN_PID,
                                {'type': 'Equipment', 'name': 'Equipment priorytetowe', 'owner': 'Elektryka', 'priority': '10',
                                 'path': f'projects/{CONN_PID}/EquipmentB.xlsx'})
    do_import(env, 'Equipment', eq_file([['M-01', 'Silnik wg listy A', '007', 'tak', '']]), EQ_CFG)
    do_import(env, 'IO List', io_file([['DI-1', 'M-01', 1]]), IO_CFG)
    src = connect.source(env['ctl'], winner)
    p = connect.preview(env['data'], env['ctl'], src, eq_file([['M-01', 'Silnik wg listy B', '008', 'tak', '']]), EQ_CFG, NOW, actor=ADMIN)
    connect.commit(env['data'], env['ctl'], env['root'], src, p['token'], eq_file([['M-01', 'Silnik wg listy B', '008', 'tak', '']]),
                   ADMIN, NOW.date(), NOW, None)
    connect.add_relation(env['ctl'], ADMIN, CONN_PID, {'name': 'Urządzenie → I/O', 'cardinality': '1:N', 'from_source': env['ids']['Equipment'],
                                                       'from_field': 'tag', 'to_source': env['ids']['IO List'], 'to_field': 'device'})
    entry = next(e for e in control.registry(env['ctl']) if e['project_id'] == CONN_PID)
    store.record_source(env['data'], Snapshot(CONN_PID, entry['workbook'], '1' * 64, (), ()), NOW.date(), NOW)  # primary schedule
    moment = store.utc_stamp(NOW)
    ps = connect.project_state(env['data'], entry, moment)
    assert ps['state'][('Equipment', 'M-01')]['description'] == 'Silnik wg listy B'  # priority 10 wins in the model
    card = next(c for c in connect.device_cards(env['data'], env['ctl'], entry, moment)['cards'] if c['key'] == 'M-01')
    meta = card['meta'][env['ids']['Equipment']]
    assert card['records'][env['ids']['Equipment']]['description'] == 'Silnik wg listy A'  # the relation's own source record
    assert meta['source_id'] == env['ids']['Equipment'] and meta['model_source'] == winner  # ... explicitly labelled
    io_meta = card['links']['Urządzenie → I/O']['meta']['DI-1']
    assert io_meta['source_id'] == env['ids']['IO List'] and io_meta['model_source'] is None
