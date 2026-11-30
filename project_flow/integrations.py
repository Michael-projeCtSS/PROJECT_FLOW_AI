"""Integration Center (Sprint 08 / ETAP G): one honest overview of every integration and operational area.

Every state comes from the module that owns it (ai.service, source_io, mailcenter, scheduler, automation_runtime, ops) —
nothing is inferred or optimistic. "połączona" appears only for a configuration verified by a deliberate test or a
successful real read/sync; a Graph token alone is "poświadczenia poprawne"; synthetic mail is "syntetyczna"; areas that
do not apply in the current mode are marked unavailable with the reason. Actions link to the pages that perform them.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from . import automation_runtime, control, mailcenter, ops, reports, scheduler, secret_store, source_io
from .ai import policy as ai_policy
from .ai import service as ai_service

STATES = {
    'NOT_CONFIGURED': ('nieskonfigurowana', 'neutral'), 'DISABLED': ('wyłączona', 'neutral'), 'READY_TO_TEST': ('gotowa do testu', 'info'),
    'CONNECTED': ('połączona', 'ok'), 'CREDENTIALS_OK': ('poświadczenia poprawne', 'info'), 'ERROR': ('błąd', 'danger'),
    'NO_PERMISSION': ('brak uprawnień', 'danger'), 'LOCAL': ('tryb lokalny (bez modelu)', 'neutral'), 'SYNTHETIC': ('syntetyczna (demonstracja)', 'info'),
    'READ_OK': ('ostatni odczyt poprawny', 'ok'), 'DEFERRED': ('odczyt odroczony', 'warn'), 'PAUSED': ('wstrzymany (kill switch)', 'neutral'),
    'ACTIVE': ('aktywny', 'ok'), 'UNAVAILABLE': ('niedostępne w tym trybie', 'neutral'), 'OK': ('w porządku', 'ok'), 'WARN': ('wymaga uwagi', 'warn'),
}


def _section(key, title, icon, code, details, actions, rows=None, checked_at=''):
    label, tone = STATES[code]
    return {'key': key, 'title': title, 'icon': icon, 'code': code, 'state': label, 'tone': tone, 'details': [d for d in details if d],
            'actions': actions, 'rows': rows or [], 'checked_at': checked_at}


def _link(label, href):
    return {'label': label, 'href': href}


def _unavailable(label, reason):
    return {'label': label, 'unavailable': reason}


def _ai(conn_ctl) -> dict:
    st, u, s = ai_service.state(conn_ctl), ai_service.usage(conn_ctl), ai_service.settings(conn_ctl)
    code = st['code']
    budget = f"budżet: {u['external_tokens']} z {u['budget_tokens']} tokenów w miesiącu" if st['external'] else ''
    allowed = conn_ctl.execute("SELECT count(*) FROM project_ai_policy WHERE external_max_class != 'NONE'").fetchone()[0]
    return _section('ai', 'Dostawcy AI', 'spark', code, [st['label'] + (f" · model {s['model']}" if s['model'] else ''), st['detail'], budget,
                    f'projekty dopuszczające zewnętrzne modele: {allowed} (domyślnie żaden)'],
                    [_link('Konfiguracja i test połączenia', '/admin/ai')], checked_at=st['checked_at'])


def _sources(conn_ctl, conn_data, now: datetime) -> tuple[dict, dict, dict]:
    active = [s for p in control.projects(conn_ctl, include_archived=False) for s in p['sources'] if s['active']]
    monitored = [s for s in active if s['monitored']]
    status = {s['source_id']: source_io.status(conn_ctl, s['source_id']) for s in monitored}
    today, stamp = reports.warsaw(now).date(), reports.utc_text(now)

    def outcome(s):
        st = status.get(s['source_id'])
        if st:
            return st['outcome'], st['code']
        engine = reports.source_status(conn_data, s['project_id'], source_io.connect.engine_id(s), today, 0, stamp)
        return {'AVAILABLE': 'OK', 'STALE': 'OK', 'UNAVAILABLE': 'FAILED'}.get(engine['status'], 'NEVER'), engine.get('error_code') or ''

    def summary(group):
        outcomes = [outcome(s) for s in group]
        if not group:
            return 'NOT_CONFIGURED'
        if any(o == 'FAILED' for o, _ in outcomes):
            return 'NO_PERMISSION' if any(c == 'ACCESS_DENIED' for o, c in outcomes if o == 'FAILED') else 'ERROR'
        if any(o == 'DEFERRED' for o, _ in outcomes):
            return 'DEFERRED'
        if any(o == 'NEVER' for o, _ in outcomes):
            return 'READY_TO_TEST'
        return 'READ_OK'

    def rows(group):
        return [{'name': f"{s['project_id']} · {s['name']}", 'kind': s['location_kind'], 'value': ' '.join(x for x in outcome(s) if x)} for s in group]
    local = [s for s in monitored if s['location_kind'] == 'LOCAL']
    excel = _section('excel', 'Źródła Excel', 'file', summary(monitored),
                     [f'monitorowane źródła: {len(monitored)} (lokalne {len(local)}, sieciowe '
                      f"{sum(s['location_kind'] == 'NETWORK' for s in monitored)}, SharePoint {sum(s['location_kind'] == 'SHAREPOINT' for s in monitored)})",
                      'pliki tylko do odczytu; stan z ostatniego rzeczywistego odczytu'],
                     [_link('Źródła danych', '/admin/sources'), _link('Lokalizacje źródeł', '/admin/source-locations')], rows(monitored)[:20])
    network = [s for s in monitored if s['location_kind'] == 'NETWORK']
    roots = source_io.roots(conn_ctl, active_only=True)
    folders = _section('network', 'Foldery sieciowe', 'folder', 'NOT_CONFIGURED' if not roots else summary(network) if network else 'READY_TO_TEST',
                       [f'zatwierdzone foldery: {len(roots)}', f'źródła w folderach: {len(network)}'],
                       [_link('Zatwierdzone foldery', '/admin/source-locations')], rows(network)[:20])
    graph_st = source_io.graph_state(conn_ctl)
    sharepoint = [s for s in monitored if s['location_kind'] == 'SHAREPOINT']
    levels = [source_io.access(conn_ctl, s)['level'] for s in sharepoint]
    code = graph_st['code']
    if code == 'CREDENTIALS_OK' and sharepoint:
        verified = summary(sharepoint)
        code = 'CONNECTED' if verified == 'READ_OK' and all(lv == 'SOURCE' for lv in levels) else \
            ('NO_PERMISSION' if 'DENIED' in levels or verified == 'NO_PERMISSION' else verified if verified in ('ERROR', 'DEFERRED') else 'CREDENTIALS_OK')
    sp = _section('sharepoint', 'SharePoint (Microsoft Graph)', 'database', code,
                  [graph_st['detail'], f"źródła SharePoint: {len(sharepoint)}, dostęp zweryfikowany do pliku: {levels.count('SOURCE')}, odmowa: {levels.count('DENIED')}",
                   'uprawnienie aplikacji: Sites.Selected (nadaje IT)'],
                  [_link('Poświadczenia i test', '/admin/source-locations')],
                  [{'name': f"{s['project_id']} · {s['name']}", 'kind': 'SHAREPOINT', 'value': source_io.access(conn_ctl, s)['label']} for s in sharepoint][:20],
                  graph_st['checked_at'])
    return excel, folders, sp


def _mail(conn_ctl, user: dict | None) -> dict:
    s = mailcenter.settings(conn_ctl)
    if not s['enabled']:
        code = 'DISABLED'
    elif s['provider'] == 'synthetic':
        code = 'SYNTHETIC'
    elif source_io.graph_state(conn_ctl)['code'] != 'CREDENTIALS_OK' or not s['mailbox']:
        code = 'NOT_CONFIGURED'
    elif s['last_outcome'] == 'FAILED':
        code = 'NO_PERMISSION' if s['last_error'] == 'ACCESS_DENIED' else 'ERROR'
    else:
        code = 'CONNECTED' if s['last_outcome'] in ('OK', 'PARTIAL') else 'READY_TO_TEST'  # PARTIAL: continues next run
    return _section('mail', 'Poczta (tylko odczyt)', 'mail', code,
                    [f"dostawca: {s['provider']}" + (f", skrzynka {s['mailbox']}" if s['mailbox'] else ''),
                     f"ostatnia synchronizacja: {s['last_sync_at'] or '—'}" + (f" ({s['last_error']})" if s['last_error'] else ''),
                     f"retencja treści: {s['retention_days']} dni · brak wysyłki (bez Mail.Send), bez załączników"],
                    [_link('Konfiguracja poczty', '/admin/mail'),
                     _link('Centrum korespondencji', '/mail-center') if user and mailcenter.can_open_center(conn_ctl, user)
                     else _unavailable('Centrum korespondencji', 'wymaga roli kierownika projektu lub uprawnienia MAIL_TRIAGE')],
                    checked_at=s['last_sync_at'])


def _scheduler(conn_ctl, background: bool) -> dict:
    s, jobs = scheduler.settings(conn_ctl), scheduler.jobs(conn_ctl)
    enabled, failed = [j for j in jobs if j['enabled']], [j for j in jobs if j['status'] == 'FAILED']
    code = 'ERROR' if failed else 'PAUSED' if s['kill_switch'] else 'ACTIVE' if enabled and background else 'READY_TO_TEST' if enabled else 'DISABLED'
    return _section('scheduler', 'Harmonogram', 'calendar', code,
                    [f"kill switch: {'włączony' if s['kill_switch'] else 'wyłączony'}", f'zadania włączone: {len(enabled)} z {len(jobs)}, z błędem: {len(failed)}',
                     f"pętla w tle: {'uruchomiona' if background else 'nieuruchomiona (config.json: scheduler_thread)'}"],
                    [_link('Harmonogram automatyzacji', '/admin/scheduler')], [{'name': j['job_key'], 'kind': j['job_type'], 'value': j['status']} for j in failed][:10])


def _automation(conn_ctl, conn_data, now: datetime) -> dict:
    s = automation_runtime.settings(conn_ctl)
    active = sum(len(automation_runtime.active_rules(conn_ctl, conn_data, e['project_id'], now)) for e in control.registry(conn_ctl))
    code = 'PAUSED' if s['kill_switch'] else 'ACTIVE' if active else 'DISABLED'
    return _section('automation', 'Automatyzacje', 'flow', code,
                    [f"kill switch: {'włączony' if s['kill_switch'] else 'wyłączony'}", f'aktywne reguły (zatwierdzona aktywacja): {active}',
                     f"limity: {s['max_actions_per_run']} działań na przebieg, {s['max_actions_per_rule_day']} na regułę dziennie"],
                    [_link('Reguły automatyzacji', '/admin/automation')])


def _backup(home) -> dict:
    if not home:
        return _section('backup', 'Kopie zapasowe', 'database', 'UNAVAILABLE', ['sesja demonstracyjna nie przechowuje trwałych danych'],
                        [_unavailable('Utwórz kopię', 'tylko w trybie LOCAL/TEST')])
    lay = ops.Layout(home)
    items = ops.backups(lay)
    cfg = ops._config_or_default(lay)
    stale = not items or ops.auto_backup_due(lay, {**cfg, 'auto_backup_hours': max(cfg.get('auto_backup_hours') or 48, 48)})
    return _section('backup', 'Kopie zapasowe', 'database', 'WARN' if stale else 'OK',
                    [f"kopie: {len(items)}, najnowsza: {items[0]['name'] if items else 'brak'}", 'obie bazy + konfiguracja + projects/, bez sekretów',
                     'odtwarzanie: python -m project_flow.ops restore (aplikacja zatrzymana)'],
                    [_link('Operacje i kopie', '/admin/operations')])


def _security(conn_ctl, cfg) -> dict:
    admins = conn_ctl.execute("SELECT count(*) FROM users WHERE system_role = 'ADMIN' AND active = 1").fetchone()[0]
    perms = dict(conn_ctl.execute('SELECT permission, count(*) FROM user_permissions GROUP BY permission').fetchall())
    secrets_present = [n for n in secret_store.NAMES if secret_store.status(n)['present']]
    loopback = cfg.bind_host in ops.LOOPBACK
    code = 'OK' if loopback and admins >= 1 else 'WARN'
    return _section('security', 'Bezpieczeństwo', 'shield', code,
                    [f"nasłuch: {cfg.bind_host} ({'tylko ten komputer' if loopback else 'UWAGA: adres sieciowy'}) · tryb {cfg.mode} · PRODUCTION zablokowany",
                     f"administratorzy: {admins} · AI_EXTERNAL: {perms.get('AI_EXTERNAL', 0)} · MAIL_TRIAGE: {perms.get('MAIL_TRIAGE', 0)}",
                     'sekrety obecne (tylko informacja o obecności): ' + (', '.join(secrets_present) or 'brak'),
                     f"klasy danych dla modeli: {', '.join(ai_policy.CLASSES)}; domyślnie dane firmowe nie opuszczają aplikacji"],
                    [_link('Użytkownicy', '/admin/users'), _link('Dziennik audytu', '/admin/audit')])


def _diagnostics(conn_ctl, conn_data, home) -> dict:
    if home:
        d = ops.diagnostics(ops.Layout(home))
        bad = [c for c in d['checks'] if c['status'] == 'ERROR']
        warn = [c for c in d['checks'] if c['status'] == 'WARN']
        return _section('diagnostics', 'Diagnostyka', 'chart', 'ERROR' if bad else 'WARN' if warn else 'OK',
                        [f"{c['name']}: {c['status']} — {c['detail']}" for c in bad + warn] or ['wszystkie kontrole poprawne'],
                        [_link('Pełna diagnostyka', '/admin/operations')])
    expected = ops.expected_versions()
    versions = {'data': conn_data.execute('PRAGMA user_version').fetchone()[0], 'control': conn_ctl.execute('PRAGMA user_version').fetchone()[0]}
    ok = versions == expected
    return _section('diagnostics', 'Diagnostyka', 'chart', 'OK' if ok else 'ERROR',
                    [f"schematy: dane v{versions['data']}, kontrola v{versions['control']} (oczekiwane v{expected['data']}, v{expected['control']})",
                     'pełna diagnostyka (kopie, dysk, dziennik) w trybie LOCAL/TEST'], [_link('Panel administratora', '/admin')])


def overview(conn_ctl, conn_data, cfg, now: datetime | None = None, user: dict | None = None) -> list[dict]:
    now = now or datetime.now(timezone.utc)
    excel, folders, sharepoint = _sources(conn_ctl, conn_data, now)
    return [_ai(conn_ctl), excel, sharepoint, folders, _mail(conn_ctl, user), _scheduler(conn_ctl, cfg.scheduler_thread),
            _automation(conn_ctl, conn_data, now), _backup(cfg.home), _security(conn_ctl, cfg), _diagnostics(conn_ctl, conn_data, cfg.home)]
