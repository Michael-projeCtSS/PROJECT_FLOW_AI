"""A06 (Alpha 2 final hardening): relation configuration and the shared fields of device cards.

1. The join field that relation_fields() always kept does NOT reveal a new value: on every card a department sees, a
   shared record's join value equals the card key, which is a field of the department's own record on that card
   (verified for every UAT role) — NOT_REPRODUCIBLE as a leak.
2. A record of a kind WITHOUT an explicit shared-field list (e.g. another department's handoff joined to a document)
   was still listed with its identifier and join field — CONFIRMED, now default-deny (omitted).
3. A relation could be configured on any mapped field (e.g. a serial number); relation fields must now be on the
   explicit shared list of their record kind — needed I/O, FAT/SAT, change and document relations stay possible.
"""
import pytest

from project_flow import acl, connect, control, store
from test_connect import ADMIN, EQ_CFG, IO_CFG, NOW, PID as CONN_PID, do_import, env, eq_file, io_file, xlsx  # noqa: F401
from test_device_cards_acl import cards_for, every_record
from test_uat import plant, uat_project  # noqa: F401
from project_flow.core import Snapshot

HO_HEADERS = ['Id', 'Zadanie', 'Od', 'Do', 'Dokument']
HO_CFG = {'sheet': 'H', 'header_row': 1, 'key': 'handoff_id',
          'columns': {'Id': {'field': 'handoff_id', 'type': 'text', 'required': True},
                      'Zadanie': {'field': 'source_task_id', 'type': 'text', 'required': True},
                      'Od': {'field': 'from_department', 'type': 'text', 'required': True},
                      'Do': {'field': 'to_department', 'type': 'text', 'required': True},
                      'Dokument': {'field': 'doc_id', 'type': 'text'}}}
DOC_CFG = {'sheet': 'Dokumenty', 'header_row': 1, 'key': 'doc_id',
           'columns': {'Nr dokumentu': {'field': 'doc_id', 'type': 'text', 'required': True},
                       'Tytuł': {'field': 'title', 'type': 'text', 'required': True},
                       'Rewizja': {'field': 'revision', 'type': 'text', 'required': True},
                       'Status': {'field': 'status', 'type': 'text', 'required': True}}}


def test_join_values_never_reveal_more_than_the_departments_own_records(plant):
    for username in uat_project.USERS:
        if username == 'uat-kierownik':
            continue
        view, state, scope = cards_for(plant, username)
        for card in view['cards']:
            own_values = {v for meta, fields in every_record(card) if not meta['shared'] for v in fields.values()}
            for meta, fields in every_record(card):
                if meta['shared'] and meta['join_field'] in fields:
                    assert fields[meta['join_field']] == card['key'] and card['key'] in own_values, (username, card['key'])


def project_with_handoffs(env):
    """Documents of Automatyka joined by doc_id to a handoff between two OTHER departments."""
    hid = connect.add_source(env['ctl'], ADMIN, env['root'], CONN_PID, {'type': 'Handoffs', 'name': 'Przekazania', 'owner': 'Elektryka',
                                                                         'path': f'projects/{CONN_PID}/przekazania.xlsx'})
    env['ids']['Handoffs'] = hid
    docs = xlsx('Dokumenty', ['Nr dokumentu', 'Tytuł', 'Rewizja', 'Status'], [['D-1', 'Schemat', 'A', 'DRAFT']])
    do_import(env, 'Documents', docs, DOC_CFG)
    do_import(env, 'Handoffs', xlsx('H', HO_HEADERS, [['H-77', 'T-EL-9', 'Elektryka', 'Montaż', 'D-1']]), HO_CFG)
    entry = next(e for e in control.registry(env['ctl']) if e['project_id'] == CONN_PID)
    store.record_source(env['data'], Snapshot(CONN_PID, entry['workbook'], '1' * 64, (), ()), NOW.date(), NOW)  # primary schedule
    return entry


def test_records_of_kinds_without_a_shared_list_are_not_shown(env):
    entry = project_with_handoffs(env)
    env['ctl'].execute("INSERT INTO source_relations (project_id, name, from_source_id, from_field, to_source_id, to_field, cardinality) "
                       "VALUES (?, 'Dokument → przekazania', ?, 'doc_id', ?, 'doc_id', '1:N')",  # configured before this rule
                       (CONN_PID, env['ids']['Documents'], env['ids']['Handoffs']))
    role = next(r for d, r in entry['workflow']['departments'].items() if d == 'Automatyka')
    view = connect.device_cards(env['data'], env['ctl'], entry, store.utc_stamp(NOW), scope=acl.scope_for(entry, role))
    (card,) = [c for c in view['cards'] if c['key'] == 'D-1']  # Automatyka owns the document
    link = card['links']['Dokument → przekazania']
    assert link['matches'] == [] and 'H-77' not in str(card)  # another departments' handoff: no identifier, no join field


@pytest.mark.parametrize('ends, allowed', [
    (('Equipment', 'serial', 'IO List', 'device'), False),  # a serial number is not a shared identifier
    (('Equipment', 'install_date', 'IO List', 'device'), False),  # an installation date neither
    (('Equipment', 'tag', 'IO List', 'device'), True),  # the I/O relation of device cards stays possible
])
def test_relation_fields_must_be_shared_identifiers_of_their_kind(env, ends, allowed):
    do_import(env, 'Equipment', eq_file(), EQ_CFG)
    do_import(env, 'IO List', io_file(), IO_CFG)
    form = {'name': 'Relacja testowa', 'cardinality': '1:N', 'from_source': env['ids'][ends[0]], 'from_field': ends[1],
            'to_source': env['ids'][ends[2]], 'to_field': ends[3]}
    if allowed:
        assert connect.add_relation(env['ctl'], ADMIN, CONN_PID, form)
    else:
        with pytest.raises(connect.ConnectError, match='współdzielon'):
            connect.add_relation(env['ctl'], ADMIN, CONN_PID, form)

