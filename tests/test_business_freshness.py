"""PF-013 (CT-08): technical freshness (the file was read correctly) and business freshness (when the owner last updated
the data) are shown as two different things, with a per-project policy and a per-record confirmation hint.

The schedule's own contract (P00) already rejects rows older than 7 days; the policy (`workflow.freshness.
business_max_age_days`, default 14) matters for stricter projects and for mapped sources, which either map an
`updated_at` column or are named as sources WITHOUT a business date (e.g. a material list whose deliveries nobody
confirmed — a successful daily read must not look like a confirmation).
"""
import html
import json
import sqlite3
from datetime import date

from project_flow import connect as connect_mod, control, demo, model, store
from project_flow.store import connect, ingest_project
from project_flow.web import data as web_data
from project_flow.web.demo_setup import prepare_demo
from test_connect import ADMIN, EQ_CFG, NOW as CONN_NOW, PID as CONN_PID, do_import, env, xlsx  # noqa: F401
from test_web import PASSWORD, login, make_client


def workspace(tmp_path, updated: dict[str, str] | None = None, everything: str | None = None, policy: int | None = None,
              include_demo_d=False):
    ws = prepare_demo(tmp_path, password=PASSWORD, include_demo_d=include_demo_d)
    make_client(ws)  # the registry lives in the control database from now on
    if policy is not None:
        ctl = sqlite3.connect(ws['auth_db'])
        ctl.execute("UPDATE projects SET workflow_json = json_set(workflow_json, '$.freshness', json(?)) WHERE project_id = 'DEMO-C'",
                    (json.dumps({'business_max_age_days': policy}),))
        ctl.commit()
        ctl.close()
    rows = demo.base_data()
    for row in rows['Tasks']:
        row[7] = (updated or {}).get(row[1], everything or row[7])
    demo.write_workbook(ws['root'] / demo.SOURCE, rows)
    conn = connect(ws['data_db'])
    assert ingest_project(conn, ws['root'], demo.PROJECT, date(2026, 11, 28), demo.REPORT_NOW)['outcome'] in ('NEW', 'UNCHANGED', 'REACTIVATED')
    conn.close()
    return ws


def page(ws, user, view='dashboard', project='DEMO-C'):
    client = make_client(ws)
    assert login(client, user).status_code == 303
    r = client.get(f'/p/{project}/{view}')
    assert r.status_code == 200
    return html.unescape(r.text)


def test_read_date_and_owner_update_date_are_two_labels(tmp_path):
    text = page(workspace(tmp_path), 'kierownik')
    assert 'Ostatni poprawny odczyt pliku:' in text and 'dane zaktualizowane przez właściciela: 2026-11-27 (wiek: 1 d.)' in text
    assert '(aktualność techniczna)' in text and '(aktualność biznesowa)' in text and 'potwierdź u właściciela danych' not in text


def test_file_read_today_but_older_than_the_project_policy_is_flagged(tmp_path):
    ws = workspace(tmp_path, everything='2026-11-22', policy=3)  # accepted by P00 (6 days), older than this project's 3
    text = page(ws, 'kierownik')
    assert 'Dane źródłowe nieaktualne' not in text and 'Źródło danych niedostępne' not in text  # technically fresh
    assert 'starsze niż 3 dni — potwierdź u właściciela danych' in text


def test_one_old_record_in_a_correctly_read_file_needs_confirmation(tmp_path):
    ws = workspace(tmp_path, updated={'C-PU-01': '2026-11-23'}, policy=3)  # one record 5 days old, the rest current
    text = page(ws, 'kierownik', 'project')
    assert 'starsze niż 3 dni' not in text  # the file as a whole is current
    assert 'dane sprzed 5 d. — potwierdź' in text and 'dane sprzed 1 d.' not in text
    conn = connect(ws['data_db'])
    try:
        access = web_data.access_for({'projects': {'DEMO-C': 'PROJECT_MANAGER'}}, 'DEMO-C', ws['root'])
        _, state = web_data.snapshot(conn, access, demo.REPORT_NOW)
        rows = {r['task_id']: r for r in web_data.task_rows(state, set(web_data.of(state, 'Task')), date(2026, 11, 28), access)}
    finally:
        conn.close()
    assert rows['C-PU-01']['needs_confirmation'] and rows['C-PU-01']['business_age_days'] == 5
    assert not rows['C-EL-01']['needs_confirmation'] and rows['C-EL-01']['updated_at'] == '2026-11-27'


def test_sources_without_a_business_date_are_named(tmp_path):
    ws = workspace(tmp_path, include_demo_d=True)
    text = page(ws, 'kierownik', project='DEMO-D')
    assert 'bez daty aktualizacji biznesowej (stan potwierdzaj u właściciela)' in text and 'DEMO-D:materials' in text


def test_mapped_update_column_gives_a_source_its_business_date(env):
    cfg = {**EQ_CFG, 'columns': {**EQ_CFG['columns'], 'Aktualizacja': {'field': 'updated_at', 'type': 'date'}}}
    raw = xlsx('Equipment', ['Tag', 'Description', 'Serial No', 'Commissioned', 'Install date', 'Aktualizacja'],
               [['M-01', 'Silnik', '007', 'tak', '', '2026-10-01'], ['M-02', 'Pompa', '008', 'nie', '', '2026-10-20']])
    do_import(env, 'Equipment', raw, cfg)
    sid = env['ids']['Equipment']
    moment = store.utc_stamp(CONN_NOW)
    fresh = model.business_freshness(env['data'], CONN_PID, sid, CONN_NOW.date(), 14, moment)
    assert fresh['business_updated_at'] == '2026-10-20' and fresh['business_state'] == 'OLD' and fresh['business_age_days'] == 31
    docs = model.business_freshness(env['data'], CONN_PID, env['ids']['Documents'], CONN_NOW.date(), 14, moment)
    assert docs['business_state'] == 'NOT_INGESTED'


def test_policy_is_per_project_and_bounded():
    assert model.business_max_age({'workflow': {'freshness': {'business_max_age_days': 3}}}) == 3
    for bad in (-1, 400, '7', True, None):
        assert model.business_max_age({'workflow': {'freshness': {'business_max_age_days': bad}}}) == model.BUSINESS_MAX_AGE_DAYS
    assert model.business_max_age({}) == model.BUSINESS_MAX_AGE_DAYS
