"""PF-010 (CT-07): the read-only Graph mail sync continues past the page budget of one run.

Mock Graph mailbox with 25 delta pages (more than the 20-page budget of a run): the first run stores 20 pages and a
persistent checkpoint (outcome PARTIAL), the next run — also after a restart (new connection) — finishes and moves the
delta cursor. A failure in the middle, a repeated page, an expired checkpoint link and a changed mailbox neither
duplicate nor lose messages.
"""
from project_flow import mailcenter
from test_approvals import dbs, user  # noqa: F401
from test_live_mail import BASE, MAILBOX, NOW, Mailbox, graph_mail, msg, ws  # noqa: F401

PAGES = 25


def big_mailbox(repeat_page: int | None = None) -> Mailbox:
    box = Mailbox()
    box.pages = {}
    for n in range(1, PAGES + 1):
        url = BASE if n == 1 else f'{BASE}?$skiptoken=p{n}'
        mid = f'M{n - 1:02d}' if repeat_page == n else f'M{n:02d}'  # a repeated page delivers the previous message again
        page = {'value': [msg(mid, conv=f'C{n}', imid=f'<{mid}@example.com>')]}
        page['@odata.nextLink' if n < PAGES else '@odata.deltaLink'] = f'{BASE}?$skiptoken=p{n + 1}' if n < PAGES else f'{BASE}?$deltatoken=d1'
        box.pages[url] = page
    return box


def stored(ctl) -> list[str]:
    return [r[0] for r in ctl.execute("SELECT provider_id FROM mail_messages WHERE provider = 'graph' ORDER BY provider_id")]


def checkpoint(ctl):
    return ctl.execute("SELECT cursor FROM mail_cursors WHERE provider = 'graph' AND folder = ?", (mailcenter.CHECKPOINT,)).fetchone()


def cursor(ctl):
    row = ctl.execute("SELECT cursor FROM mail_cursors WHERE provider = 'graph' AND folder = 'inbox'").fetchone()
    return row[0] if row else None


def test_mailbox_larger_than_the_page_budget_completes_over_several_runs(ws, monkeypatch):
    ctl = graph_mail(ws, monkeypatch, big_mailbox())
    first = mailcenter.sync(ctl, NOW)
    assert (first['outcome'], first['pages'], first['new']) == ('PARTIAL', 20, 20)
    assert checkpoint(ctl) is not None and cursor(ctl) is None  # progress saved; the delta cursor not yet
    assert mailcenter.settings(ctl)['last_outcome'] == 'PARTIAL'
    ctl.close()
    restarted, _ = dbs(ws)  # a restart between batches: only the database state carries over
    second = mailcenter.sync(restarted, NOW)
    assert (second['outcome'], second['new'], second['duplicates']) == ('OK', PAGES - 20, 0)
    assert stored(restarted) == [f'M{n:02d}' for n in range(1, PAGES + 1)]
    assert checkpoint(restarted) is None and cursor(restarted) == f'{BASE}?$deltatoken=d1'


def test_failure_in_the_middle_keeps_progress_and_loses_nothing(ws, monkeypatch):
    box = big_mailbox()
    box.faults[f'{BASE}?$skiptoken=p7'] = 503
    ctl = graph_mail(ws, monkeypatch, box)
    failed = mailcenter.sync(ctl, NOW)
    assert failed['outcome'] == 'FAILED' and failed['new'] == 6 and cursor(ctl) is None
    del box.faults[f'{BASE}?$skiptoken=p7']
    resumed = mailcenter.sync(ctl, NOW)  # continues at page 7 (the checkpoint), not from the beginning
    assert (resumed['outcome'], resumed['pages'], resumed['new'], resumed['duplicates']) == ('OK', PAGES - 6, PAGES - 6, 0)
    assert stored(ctl) == [f'M{n:02d}' for n in range(1, PAGES + 1)]


def test_repeated_page_and_expired_checkpoint_do_not_duplicate(ws, monkeypatch):
    box = big_mailbox(repeat_page=5)  # page 5 repeats message M04
    ctl = graph_mail(ws, monkeypatch, box)
    first = mailcenter.sync(ctl, NOW)
    assert first['outcome'] == 'PARTIAL' and first['duplicates'] == 1
    box.faults[f'{BASE}?$skiptoken=p21'] = 410  # the saved paging link expired: the cycle starts again from its base
    second = mailcenter.sync(ctl, NOW)
    assert second['outcome'] == 'PARTIAL' and second['new'] == 0 and second['duplicates'] == 20
    del box.faults[f'{BASE}?$skiptoken=p21']
    third = mailcenter.sync(ctl, NOW)
    assert third['outcome'] == 'OK' and third['new'] == PAGES - 20
    expected = sorted({f'M{n:02d}' for n in range(1, PAGES + 1)} - {'M05'})
    assert stored(ctl) == expected and len(stored(ctl)) == len(set(stored(ctl)))


def test_checkpoint_of_another_mailbox_is_discarded(ws, monkeypatch):
    ctl = graph_mail(ws, monkeypatch, big_mailbox())
    assert mailcenter.sync(ctl, NOW)['outcome'] == 'PARTIAL'
    ctl.execute("UPDATE mail_cursors SET cursor = json_set(cursor, '$.binding', 'inna-skrzynka') WHERE folder = ?", (mailcenter.CHECKPOINT,))
    again = mailcenter.sync(ctl, NOW)  # starts over from the beginning; dedup keeps the 20 stored messages single
    assert again['outcome'] == 'PARTIAL' and again['new'] == 0 and again['duplicates'] == 20
    assert len(stored(ctl)) == 20 and MAILBOX
