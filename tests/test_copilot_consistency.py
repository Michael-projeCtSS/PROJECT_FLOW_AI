"""Consistency check of A06 (Alpha 2 final hardening): the relation exception exists on device cards only.

Copilot answers, search and department reports apply the record rule. Found on the way: the assistant's I/O answer for
the owner of the signals was rejected by the evidence validator (the device tag in an own I/O record was not "known")
and the view turned the ValueError into HTTP 500 — the validator now accepts values of authorised records' fields and
the view shows a refusal instead of an error.
"""
from project_flow import acl, connect, control, store
from test_uat import plant, uat_project  # noqa: F401



def test_copilot_search_and_reports_stay_within_the_record_rule(plant):
    """The relation exception exists on device cards only: Copilot answers, search and department reports never show
    another department's record that the shared record rule hides."""
    import re as _re
    from datetime import datetime, timezone
    from project_flow import copilot
    from project_flow.web import auth as web_auth
    from test_approvals import user
    ctl, data = web_auth.connect(plant['lay'].auth_db), store.connect(plant['lay'].data_db)
    try:
        entry = next(e for e in control.registry(ctl) if e['project_id'] == uat_project.PROJECT)
        now = datetime.now(timezone.utc)
        state = connect.project_state(data, entry, store.utc_stamp(now))['state']
        for username, (_, _, role) in uat_project.USERS.items():
            scope = acl.scope_for(entry, role)
            for question in ('Lista I/O', 'Jakie urządzenia są w projekcie?'):
                answer, ctx = copilot.ask(ctl, data, user(ctl, username), uat_project.PROJECT, question, now)
                for kind, key in ctx.state:
                    assert acl.visible(state, kind, key, scope), (username, kind, key)
                text = '\n'.join(answer.lines)
                for key in _re.findall(r'\b(?:AI|DI|DO|AO)-\d{4}\b', text):
                    assert acl.visible(state, 'IOPoint', key, scope), (username, key)
    finally:
        ctl.close()
        data.close()
    page = plant['users']['uat-zakupy'].get('/search?q=T-FAT').text  # FAT/SAT tests of Rozruch are not searchable for purchasing
    assert 'T-FAT-01' not in page


def test_assistant_io_answer_for_the_owner_of_the_signals_is_not_an_error(plant):
    automatyk = plant['users']['uat-automatyk']
    from test_uat import csrf as page_csrf
    r = automatyk.c.post(f'/p/{uat_project.PROJECT}/assistant', data={'csrf': page_csrf(automatyk.get(f'/p/{uat_project.PROJECT}/assistant').text),
                                                                       'question': 'Lista I/O'}, follow_redirects=False)
    assert r.status_code == 303
    page = automatyk.get(f'/p/{uat_project.PROJECT}/assistant').text
    assert 'DI-1101' in page  # an own signal, with the device tag it refers to
