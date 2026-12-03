"""Sprint 10 / ETAP J: Diagnostics Center and the anonymised diagnostic package.

The center aggregates states the owning modules already compute (ops.diagnostics, integrations.overview, duty mode,
access requests, emergency grants) — nothing is inferred here.

The package (a ZIP with diagnostic.json and a scrubbed log excerpt) is built ONLY from an allow-list of technical facts:
versions, schema numbers, counts, state codes, error codes, check results. It never contains passwords, API keys,
tokens, message contents, workbook cells, database copies, personal data or full paths. Project identifiers are replaced
by P1, P2…; usernames, project names, source names and file names are left out; free text that slips into checks or log
lines goes through `scrub` (paths, e-mail addresses, URLs, long tokens, project ids). The administrator sees the exact
content before exporting it.
"""
from __future__ import annotations

import io
import json
import platform
import re
import sqlite3
import zipfile
from datetime import datetime, timezone
from pathlib import Path

from . import control, integrations, ops

# Sprint 12: directory names may contain spaces (C:\Users\Jan Kowalski\…) — every directory up to the last separator belongs
# to the path; the old pattern stopped at the first space and left the rest (a surname, a project folder) in the package
PATH_RE = re.compile(r'(?i)(?:\b[a-z]:[\\/]+|\\\\+|/(?:home|users|tmp|var|mnt|srv|opt)/)(?:[^"\'<>|:\r\n\\/]+[\\/]+)*[^\s"\'<>|]*')
EMAIL_RE = re.compile(r'[\w.+-]+@[\w-]+(?:\.[\w-]+)+')
URL_RE = re.compile(r'(?i)\b(?:https?|ftp|file)://[^\s"\'<>]+')
TOKEN_RE = re.compile(r'\b[A-Za-z0-9_\-+/=]{24,}\b')
SECRET_KV = re.compile(r'(?i)(password|passwd|haslo|hasło|secret|token|api[_-]?key|authorization|bearer)\s*[:=]\s*\S+')
LOG_LINES = 200


def scrub(text: str, project_map: dict[str, str] | None = None) -> str:
    out = SECRET_KV.sub(lambda m: m.group(1) + '=<ukryte>', str(text))
    out = URL_RE.sub('<adres>', out)
    out = EMAIL_RE.sub('<e-mail>', out)
    out = PATH_RE.sub('<ścieżka>', out)
    out = TOKEN_RE.sub('<ukryte>', out)
    for real, alias in sorted((project_map or {}).items(), key=lambda kv: -len(kv[0])):
        out = re.sub(rf'(?<![\w-]){re.escape(real)}(?![\w])', alias, out)
    return out


def center(conn_ctl, conn_data, cfg, now: datetime, actor: dict) -> dict:
    from .web.admin import APP_VERSION
    lay = ops.Layout(cfg.home) if cfg.home else None
    checks = ops.diagnostics(lay)['checks'] if lay else []
    sections = integrations.overview(conn_ctl, conn_data, cfg, now, actor)
    attention = [c for c in checks if c['status'] != 'OK'] + \
        [{'name': s['title'], 'status': s['code'], 'detail': s['state']} for s in sections if s['tone'] in ('warn', 'danger')]
    grants = control.emergency_grants(conn_ctl)
    to_review = control.grants_to_review(conn_ctl)
    pending = conn_ctl.execute("SELECT count(*) FROM access_requests WHERE state = 'PENDING' AND expires_at > ?",
                               (now.astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),)).fetchone()[0]
    backups = ops.backups(lay) if lay else []
    disk = ops.shutil.disk_usage(lay.home) if lay else None
    return {'version': APP_VERSION, 'mode': cfg.mode, 'schema': {'data': conn_data.execute('PRAGMA user_version').fetchone()[0],
                                                                 'control': conn_ctl.execute('PRAGMA user_version').fetchone()[0]},
            'expected': ops.expected_versions(), 'checks': checks, 'sections': sections, 'attention': attention,
            'duty_mode': control.duty_mode(conn_ctl), 'pending_requests': pending, 'emergency': grants, 'to_review': to_review,
            'last_backup': backups[0] if backups else None, 'free_mb': disk.free // 1_000_000 if disk else None,
            'python': platform.python_version(), 'sqlite': sqlite3.sqlite_version,
            'upgrade': ops.upgrade_status(lay, getattr(cfg, 'install_dir', None) or ops.install_dir()) if lay else {'available': False, 'pending': False}}


def package_content(conn_ctl, conn_data, cfg, now: datetime, actor: dict) -> dict:
    """Exactly what the package will contain (shown to the administrator before export)."""
    c = center(conn_ctl, conn_data, cfg, now, actor)
    projects = [p['project_id'] for p in control.projects(conn_ctl)]
    pmap = {pid: f'P{i + 1}' for i, pid in enumerate(sorted(projects))}
    statuses: dict[str, int] = {}
    errors: dict[str, int] = {}
    for p in control.projects(conn_ctl):
        for s in p['sources']:
            key = f"{s['type']}:{'aktywne' if s['active'] else 'wyłączone'}"
            statuses[key] = statuses.get(key, 0) + 1
    for (code, n) in conn_data.execute("SELECT error_code, count(*) FROM source_checks WHERE outcome = 'FAILED' GROUP BY error_code"):
        errors[str(code)] = n
    accounts = control.users(conn_ctl)
    runs = []
    try:
        for r in conn_ctl.execute('SELECT j.job_type, r.outcome, r.started_at, r.finished_at FROM job_runs r JOIN jobs j ON j.id = r.job_id '
                                  'ORDER BY r.id DESC LIMIT 30'):
            runs.append({'job': r[0], 'outcome': r[1], 'started_at': r[2], 'finished_at': r[3]})  # job type and outcome only, no errors text
    except sqlite3.OperationalError:
        runs = []
    log = []
    if cfg.home:
        path = Path(cfg.home) / 'logs' / 'projectflow.log'
        if path.exists():
            lines = path.read_text(encoding='utf-8', errors='replace').splitlines()[-LOG_LINES:]
            log = [scrub(line, pmap) for line in lines]
    return {
        'generated_at': now.astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
        'product': {'name': 'ProjectFlow AI', 'version': c['version'], 'mode': c['mode'], 'python': c['python'], 'sqlite': c['sqlite'],
                    'os': platform.system() + ' ' + platform.release()},
        'schema': {'current': c['schema'], 'expected': c['expected']},
        'checks': [{'name': x['name'], 'status': x['status'], 'detail': scrub(x['detail'], pmap)} for x in c['checks']],
        'integrations': [{'section': s['key'], 'state': s['code']} for s in c['sections']],
        'security': {'duty_mode': c['duty_mode'], 'pending_access_requests': c['pending_requests'], 'active_emergency_grants': len(c['emergency']),
                     'emergency_grants_to_review': len(c['to_review'])},
        'counts': {'accounts': len(accounts), 'active_accounts': sum(a['active'] for a in accounts),
                   'administrators': sum(a['active'] and a['system_role'] == 'ADMIN' for a in accounts), 'projects': len(projects),
                   'sources_by_type_state': statuses, 'failed_reads_by_error_code': errors},
        'backups': {'count': len(ops.backups(ops.Layout(cfg.home))) if cfg.home else 0,
                    'newest_created': c['last_backup']['created'] if c['last_backup'] else None, 'free_disk_mb': c['free_mb']},
        'scheduler_runs': runs,
        'log_excerpt': log,
        'excluded': ['hasła i skróty haseł', 'klucze API, sekrety, tokeny i ciasteczka', 'treść wiadomości i szkiców', 'komórki i pliki Excel',
                     'bazy danych i kopie zapasowe', 'loginy, nazwy projektów, źródeł i plików', 'pełne ścieżki, adresy e-mail i URL'],
    }


def package_zip(content: dict) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', compression=zipfile.ZIP_DEFLATED) as z:
        z.writestr('diagnostic.json', json.dumps({k: v for k, v in content.items() if k != 'log_excerpt'}, indent=2, ensure_ascii=False))
        z.writestr('log-excerpt.txt', '\n'.join(content['log_excerpt']) + '\n')
        z.writestr('README.txt', 'ProjectFlow AI — zanonimizowany pakiet diagnostyczny.\nNie zawiera: ' + '; '.join(content['excluded']) + '.\n')
    return buf.getvalue()
