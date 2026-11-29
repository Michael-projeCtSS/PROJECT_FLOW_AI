"""Live Excel sources (Sprint 08 / ETAP D): read-only adapters and the source refresh policy.

Adapters (one contract: `fetch(...) -> Fetched` or `SourceError(code)`):
  LOCAL       a file under the application's `projects/` folder (existing behaviour, path relative to the root)
  NETWORK     a file inside an APPROVED folder (`source_roots`, administrator allow-list; UNC share or local folder);
              the real path (symlinks/junctions resolved) must stay inside the approved folder — no drive browsing
  SHAREPOINT  a workbook in a SharePoint document library through Microsoft Graph (`graph.py`), read-only

Every read is checked: size limit before reading, Excel lock file (`~$name.xlsx`), a file still being written
(size or modification time changing during the read, an incomplete package), a complete ZIP package, for SharePoint the
declared size, QuickXorHash and an unchanged eTag (partial download / modified during download).

Refresh policy (`refresh`): transient conditions (Excel lock, write in progress, throttling) DEFER the read — the last
good snapshot stays in use within the project's freshness threshold — and escalate to a recorded source failure after
MAX_DEFERRALS consecutive attempts or MAX_DEFER_TIME. Every other problem (missing file, no network, revoked access,
too large, structure changed) is recorded at once as a source failure: the model shows the source as unavailable and
never silently uses older data as current. A changed sheet or renamed column is never re-mapped automatically —
the administrator confirms a new mapping in the import wizard (suggestions are shown).
"""
from __future__ import annotations

import difflib
import hashlib
import io
import json
import os
import re
import zipfile
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path, PureWindowsPath

from . import connect, control, graph, secret_store, store

CODES = {
    'SOURCE_UNAVAILABLE': 'Plik źródła nie istnieje lub jest niedostępny.',
    'NETWORK_UNAVAILABLE': 'Brak dostępu do sieci lub folderu sieciowego.',
    'ACCESS_DENIED': 'Brak uprawnień do pliku lub odwołany dostęp.',
    'SOURCE_LOCKED': 'Plik jest zablokowany przez Excel (otwarty do edycji).',
    'SOURCE_INCOMPLETE': 'Plik jest w trakcie zapisu lub niekompletny.',
    'SOURCE_PARTIAL': 'Pobrany plik jest niepełny (rozmiar lub suma kontrolna niezgodne).',
    'SOURCE_THROTTLED': 'Usługa ograniczyła liczbę zapytań — ponowienie w kolejnym cyklu.',
    'SOURCE_TOO_LARGE': 'Plik przekracza dopuszczalny rozmiar.',
    'PATH_REJECTED': 'Ścieżka odrzucona przez politykę zatwierdzonych folderów.',
    'STRUCTURE_CHANGED': 'Zmieniła się struktura skoroszytu (arkusz lub kolumny) — wymagane ponowne mapowanie.',
    'NOT_CONFIGURED': 'Źródło nie ma skonfigurowanej lokalizacji lub mapowania.',
    'GRAPH_DISABLED': 'Integracja Microsoft Graph jest wyłączona lub niezweryfikowana.',
    'GRAPH_ERROR': 'Błąd usługi Microsoft Graph.',
    'DOWNLOAD_REJECTED': 'Adres pobierania odrzucony przez politykę sieci.',
    'CONFIG_INVALID': 'Nieprawidłowa konfiguracja lokalizacji.',
}
TRANSIENT = frozenset({'SOURCE_LOCKED', 'SOURCE_INCOMPLETE', 'SOURCE_THROTTLED'})
MAX_DEFERRALS = 3
MAX_DEFER_TIME = timedelta(minutes=30)
KINDS = ('LOCAL', 'NETWORK', 'SHAREPOINT')
# never approvable: a drive root, system folders (and everything below them), the profiles folder and a whole profile
FORBIDDEN_ROOTS = re.compile(r'^[a-z]:/?$|^[a-z]:/(windows|program files|program files \(x86\)|programdata|\$recycle\.bin|'
                             r'system volume information)(/|$)|^[a-z]:/users(/[^/]+)?/?$', re.I)



class SourceError(Exception):
    def __init__(self, code: str, detail: str = '', retry_after: float | None = None):
        assert code in CODES, code
        super().__init__(code)
        self.code, self.detail, self.retry_after = code, detail[:300], retry_after

    @property
    def message(self) -> str:
        return CODES[self.code] + (f' ({self.detail})' if self.detail else '')


@dataclass
class Fetched:
    raw: bytes
    sha: str
    size: int
    version: str
    note: str = ''


# --- approved folders (allow-list) ------------------------------------------------------------------------------

def _norm(path: str) -> str:
    return path.strip().replace('\\', '/').rstrip('/')


def validate_root(root_app: Path, path: str) -> str:
    """An approved folder: absolute local folder or UNC share path; never a drive root, a system folder or the
    application's own data folder. The real path (links resolved) must equal the given path."""
    raw = path.strip()
    if not raw or len(raw) > 240 or re.search(r'[\x00-\x1f*?"<>|]', raw):
        raise SourceError('PATH_REJECTED', 'podaj pełną ścieżkę folderu')
    win = PureWindowsPath(raw)
    is_unc = raw.startswith('\\\\') or raw.startswith('//')
    if is_unc:
        parts = [p for p in _norm(raw).split('/') if p]
        if len(parts) < 2 or any(p in ('.', '..') for p in parts):
            raise SourceError('PATH_REJECTED', 'ścieżka UNC: \\\\serwer\\udział\\folder')
    elif not (win.is_absolute() or Path(raw).is_absolute()) or '..' in _norm(raw).split('/'):
        raise SourceError('PATH_REJECTED', 'ścieżka musi być bezwzględna, bez „..”')
    if FORBIDDEN_ROOTS.search(_norm(raw)):
        raise SourceError('PATH_REJECTED', 'nie można zatwierdzić katalogu głównego dysku ani folderów systemowych')
    folder = Path(raw)
    try:
        real = folder.resolve(strict=True)
    except OSError as exc:
        raise SourceError('NETWORK_UNAVAILABLE' if is_unc else 'SOURCE_UNAVAILABLE', 'folder nie istnieje lub jest niedostępny') from exc
    if not real.is_dir():
        raise SourceError('PATH_REJECTED', 'to nie jest folder')
    if _norm(str(real)).casefold() != _norm(str(folder.absolute())).casefold():
        raise SourceError('PATH_REJECTED', 'folder jest dowiązaniem lub punktem połączenia — podaj ścieżkę docelową')
    app = root_app.resolve()
    if real == app or real.is_relative_to(app) or app.is_relative_to(real):
        raise SourceError('PATH_REJECTED', 'folder nie może obejmować danych aplikacji')
    return str(real) if not is_unc else raw.replace('/', '\\').rstrip('\\')


def add_root(conn_ctl, actor: dict, root_app: Path, name: str, path: str, now: datetime) -> int:
    control.require_admin(actor)
    name = name.strip()
    if not 2 <= len(name) <= 60:
        raise SourceError('CONFIG_INVALID', 'nazwa folderu: 2–60 znaków')
    real = validate_root(root_app, path)
    with control._tx(conn_ctl, actor):
        if conn_ctl.execute('SELECT 1 FROM source_roots WHERE name = ? OR path = ?', (name, real)).fetchone():
            raise SourceError('CONFIG_INVALID', 'folder o tej nazwie lub ścieżce już istnieje')
        rid = conn_ctl.execute('INSERT INTO source_roots (name, path, created_by, created_at) VALUES (?, ?, ?, ?)',
                               (name, real, actor['username'], store.utc_stamp(now))).lastrowid
        control.audit(conn_ctl, actor, 'SOURCE_ROOT_ADDED', target=name, new={'path': real})
    return rid


def set_root_active(conn_ctl, actor: dict, root_id: int, active: bool) -> None:
    control.require_admin(actor)
    with control._tx(conn_ctl, actor):
        if not conn_ctl.execute('UPDATE source_roots SET active = ? WHERE id = ?', (int(active), root_id)).rowcount:
            raise SourceError('CONFIG_INVALID', 'nie znaleziono folderu')
        control.audit(conn_ctl, actor, 'SOURCE_ROOT_ENABLED' if active else 'SOURCE_ROOT_DISABLED', target=str(root_id))


def roots(conn_ctl, active_only: bool = False) -> list[dict]:
    keys = ('id', 'name', 'path', 'active', 'created_by', 'created_at')
    rows = conn_ctl.execute(f'SELECT {", ".join(keys)} FROM source_roots' + (' WHERE active = 1' if active_only else '') + ' ORDER BY name')
    return [dict(zip(keys, r)) for r in rows]


def validate_relative(rel: str) -> str:
    rel = rel.strip().replace('\\', '/')
    absolute = rel.startswith('/')
    rel = rel.strip('/')
    parts = rel.split('/')
    if (absolute or not rel or len(rel) > 200 or ':' in rel or not rel.lower().endswith('.xlsx') or any(p in ('', '.', '..') for p in parts)
            or parts[-1].startswith('~$') or re.search(r'[\x00-\x1f*?"<>|]', rel)):
        raise SourceError('PATH_REJECTED', 'ścieżka względna pliku .xlsx w zatwierdzonym folderze, bez „..”')
    return rel


def location_from_form(conn_ctl, kind: str, form: dict) -> dict:
    """Validated location of a NETWORK or SHAREPOINT source (LOCAL keeps using `path`)."""
    if kind == 'NETWORK':
        try:
            root_id = int(form.get('root_id') or 0)
        except ValueError as exc:
            raise SourceError('CONFIG_INVALID', 'wybierz zatwierdzony folder') from exc
        if not conn_ctl.execute('SELECT 1 FROM source_roots WHERE id = ? AND active = 1', (root_id,)).fetchone():
            raise SourceError('PATH_REJECTED', 'wybierz aktywny zatwierdzony folder')
        return {'root_id': root_id, 'relative': validate_relative(form.get('relative', ''))}
    if kind == 'SHAREPOINT':
        try:
            return graph.validate_location({'drive_id': form.get('drive_id', ''), 'item_id': form.get('item_id', ''),
                                            'item_path': form.get('item_path', '')})
        except graph.GraphError as exc:
            raise SourceError('CONFIG_INVALID', exc.detail) from exc
    raise SourceError('CONFIG_INVALID', 'nieznany rodzaj lokalizacji')


def describe(conn_ctl, src: dict) -> str:
    loc = src.get('location') or {}
    if src.get('location_kind') == 'NETWORK':
        row = conn_ctl.execute('SELECT name, path FROM source_roots WHERE id = ?', (loc.get('root_id'),)).fetchone()
        return f"{row[0]}: {row[1]}\\{loc.get('relative', '').replace('/', chr(92))}" if row else 'folder usunięty'
    if src.get('location_kind') == 'SHAREPOINT':
        return f"SharePoint {loc.get('item_path') or loc.get('item_id', '')}"
    return src.get('path') or '—'


# --- file readers ----------------------------------------------------------------------------------------------

def _zip_complete(raw: bytes) -> bool:
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as package:
            return package.testzip() is None
    except (zipfile.BadZipFile, OSError, ValueError):
        return False


def read_file(base: Path, rel: str, network: bool = False) -> Fetched:
    """Read one workbook below `base` with lock/stability/size/package checks (no writes, no listing)."""
    rel = validate_relative(rel)
    try:
        base_real = base.resolve(strict=True)
    except OSError as exc:
        raise SourceError('NETWORK_UNAVAILABLE' if network else 'SOURCE_UNAVAILABLE', 'folder niedostępny') from exc
    target = base / rel
    try:
        real = target.resolve(strict=True)
    except FileNotFoundError as exc:
        raise SourceError('SOURCE_UNAVAILABLE', rel) from exc
    except PermissionError as exc:
        raise SourceError('ACCESS_DENIED', rel) from exc
    except OSError as exc:
        raise SourceError('NETWORK_UNAVAILABLE' if network else 'SOURCE_UNAVAILABLE', rel) from exc
    if not real.is_relative_to(base_real) or target.is_symlink():
        raise SourceError('PATH_REJECTED', 'plik poza zatwierdzonym folderem lub dowiązanie')
    locked = target.with_name('~$' + target.name).exists()
    try:
        before = os.stat(real)
        if before.st_size > connect.MAX_FILE:
            raise SourceError('SOURCE_TOO_LARGE', f'{before.st_size} B > {connect.MAX_FILE} B')
        with open(real, 'rb') as stream:
            raw = stream.read(connect.MAX_FILE + 1)
        after = os.stat(real)
    except PermissionError as exc:
        raise SourceError('SOURCE_LOCKED' if locked else 'ACCESS_DENIED', rel) from exc
    except FileNotFoundError as exc:
        raise SourceError('SOURCE_UNAVAILABLE', rel) from exc
    except OSError as exc:
        if getattr(exc, 'winerror', None) in (32, 33):  # sharing / lock violation
            raise SourceError('SOURCE_LOCKED', rel) from exc
        raise SourceError('NETWORK_UNAVAILABLE' if network else 'SOURCE_UNAVAILABLE', rel) from exc
    if (after.st_size, after.st_mtime_ns) != (before.st_size, before.st_mtime_ns) or len(raw) != before.st_size:
        raise SourceError('SOURCE_INCOMPLETE', 'plik zmieniał się podczas odczytu')
    if not _zip_complete(raw):
        raise SourceError('SOURCE_INCOMPLETE', 'pakiet XLSX niekompletny lub uszkodzony')
    return Fetched(raw, connect.file_sha(raw), len(raw), str(before.st_mtime_ns), 'otwarty w Excelu (odczytano ostatnią zapisaną wersję)'
                   if locked else '')


# --- Microsoft Graph settings and state --------------------------------------------------------------------------

GRAPH_KEYS = ('tenant_id', 'client_id', 'enabled', 'connection_state', 'connection_hash', 'connection_checked_at', 'connection_detail',
              'updated_at', 'updated_by')
GRAPH_STATES = {'NOT_CONFIGURED': 'nieskonfigurowana', 'DISABLED': 'wyłączona', 'READY_TO_TEST': 'gotowa do testu', 'CONNECTED': 'połączona',
                'ERROR': 'błąd', 'NO_PERMISSION': 'brak uprawnień'}


def graph_settings(conn_ctl) -> dict:
    return dict(zip(GRAPH_KEYS, conn_ctl.execute(f'SELECT {", ".join(GRAPH_KEYS)} FROM graph_settings WHERE id = 1').fetchone()))


def _graph_hash(s: dict, source: str | None) -> str:
    return hashlib.sha256(json.dumps([s['tenant_id'], s['client_id'], source]).encode()).hexdigest()[:16]


def save_graph(conn_ctl, actor: dict, form: dict, now: datetime) -> None:
    control.require_admin(actor)
    tenant, client = str(form.get('tenant_id', '')).strip(), str(form.get('client_id', '')).strip()
    if tenant or client:
        try:
            graph.validate_ids(tenant, client)
        except graph.GraphError as exc:
            raise SourceError('CONFIG_INVALID', exc.detail) from exc
    enabled = 1 if str(form.get('enabled', '0')) in ('1', 'on') else 0
    with control._tx(conn_ctl, actor):
        conn_ctl.execute('UPDATE graph_settings SET tenant_id = ?, client_id = ?, enabled = ?, updated_at = ?, updated_by = ? WHERE id = 1',
                         (tenant, client, enabled, store.utc_stamp(now), actor['username']))
        control.audit(conn_ctl, actor, 'GRAPH_SETTINGS_CHANGED', new={'tenant_id': tenant, 'client_id': client, 'enabled': bool(enabled)})


def graph_state(conn_ctl, environ=None, reader=None) -> dict:
    s = graph_settings(conn_ctl)
    secret = secret_store.status('graph', environ, reader or secret_store._windows_read)
    out = {'secret': secret, 'checked_at': s['connection_checked_at'], 'detail': ''}

    def done(code, detail=''):
        return {**out, 'code': code, 'state': GRAPH_STATES[code], 'detail': detail}
    if not s['tenant_id'] or not s['client_id'] or not secret['present']:
        return done('NOT_CONFIGURED', 'identyfikatory aplikacji lub sekret klienta')
    if not s['enabled']:
        return done('DISABLED')
    if s['connection_hash'] != _graph_hash(s, secret['source']) or not s['connection_state']:
        return done('READY_TO_TEST', 'połączenie nie zostało zweryfikowane dla bieżącej konfiguracji')
    if s['connection_state'] == 'OK':
        return done('CONNECTED', s['connection_detail'])
    return done('NO_PERMISSION' if s['connection_state'] == 'ACCESS_DENIED' else 'ERROR', CODES.get(s['connection_state'], s['connection_state']))


def _graph_client(conn_ctl, environ=None, reader=None, transport=None) -> graph.GraphClient:
    s = graph_settings(conn_ctl)
    secret, _ = secret_store.get('graph', environ, reader or secret_store._windows_read)
    if secret is None:
        raise SourceError('GRAPH_DISABLED', 'brak sekretu klienta')
    return graph.GraphClient(graph.GraphConfig(s['tenant_id'], s['client_id']), secret, transport)


def test_graph(conn_ctl, actor: dict, now: datetime, environ=None, reader=None) -> dict:
    """Deliberate administrator test: obtain an app token (credentials valid). Reads no company data."""
    control.require_admin(actor)
    s = graph_settings(conn_ctl)
    _, source = secret_store.get('graph', environ, reader or secret_store._windows_read)
    try:
        with _graph_client(conn_ctl, environ, reader) as client:
            client.token()
        outcome, detail = 'OK', 'token aplikacji uzyskany (uprawnienia do witryn nadaje administrator IT: Sites.Selected)'
    except (graph.GraphError, SourceError) as exc:
        outcome, detail = exc.code if exc.code in CODES else 'GRAPH_ERROR', CODES.get(exc.code, exc.code)
    with control._tx(conn_ctl, actor):
        conn_ctl.execute('UPDATE graph_settings SET connection_state = ?, connection_hash = ?, connection_checked_at = ?, connection_detail = ? '
                         'WHERE id = 1', (outcome, _graph_hash(s, source), store.utc_stamp(now), detail[:200]))
        control.audit(conn_ctl, actor, 'GRAPH_CONNECTION_TEST', new={'outcome': outcome})
    return graph_state(conn_ctl, environ, reader)


def read_sharepoint(conn_ctl, location: dict, environ=None, reader=None, transport=None) -> Fetched:
    if graph_state(conn_ctl, environ, reader)['code'] != 'CONNECTED':
        raise SourceError('GRAPH_DISABLED')
    try:
        with _graph_client(conn_ctl, environ, reader, transport) as client:
            path = client.item_path(location)
            meta = client.get_json(path)
            if 'file' not in meta or not str(meta.get('name', '')).lower().endswith('.xlsx'):
                raise SourceError('SOURCE_UNAVAILABLE', 'element nie jest plikiem .xlsx')
            size = int(meta.get('size') or 0)
            if size > connect.MAX_FILE:
                raise SourceError('SOURCE_TOO_LARGE', f'{size} B > {connect.MAX_FILE} B')
            raw = client.download(location, connect.MAX_FILE)
            expected = ((meta.get('file') or {}).get('hashes') or {}).get('quickXorHash')
            if len(raw) != size or (expected and graph.quickxorhash(raw) != expected):
                raise SourceError('SOURCE_PARTIAL', f'{len(raw)} z {size} B' if len(raw) != size else 'QuickXorHash')
            if client.get_json(path).get('eTag') != meta.get('eTag'):
                raise SourceError('SOURCE_INCOMPLETE', 'plik zmieniony podczas pobierania')
    except graph.GraphError as exc:
        raise SourceError(exc.code if exc.code in CODES else 'GRAPH_ERROR', exc.detail, exc.retry_after) from exc
    if not _zip_complete(raw):
        raise SourceError('SOURCE_PARTIAL', 'pakiet XLSX niekompletny')
    return Fetched(raw, connect.file_sha(raw), len(raw), str(meta.get('eTag', '')))


# --- fetch + structure check + refresh policy ---------------------------------------------------------------------

def fetch(conn_ctl, root: Path, src: dict, environ=None, reader=None, transport=None) -> Fetched:
    kind = src.get('location_kind') or 'LOCAL'
    if not src.get('monitored'):
        raise SourceError('NOT_CONFIGURED')
    if kind == 'LOCAL':
        try:
            rel = control.validate_source_path(root, src['path'])
        except control.ControlError as exc:
            raise SourceError('PATH_REJECTED', str(exc)) from exc
        return read_file(root / 'projects', rel.split('/', 1)[1])
    if kind == 'NETWORK':
        loc = src['location']
        row = conn_ctl.execute('SELECT path FROM source_roots WHERE id = ? AND active = 1', (loc.get('root_id'),)).fetchone()
        if row is None:
            raise SourceError('PATH_REJECTED', 'zatwierdzony folder wyłączony lub usunięty')
        return read_file(Path(row[0]), validate_relative(loc.get('relative', '')), network=True)
    return read_sharepoint(conn_ctl, src['location'], environ, reader, transport)


def structure_check(raw: bytes, config: dict, source_type: str) -> None:
    """Sheet and mapped columns must still exist; a renamed column is reported with suggestions, never re-mapped."""
    cfg = connect.validate_config(config, source_type)
    try:
        names = connect.sheets(raw)
    except connect.ConnectError as exc:
        raise SourceError('SOURCE_INCOMPLETE', str(exc)) from exc
    if cfg['sheet'] not in names:
        raise SourceError('STRUCTURE_CHANGED', f"brak arkusza „{cfg['sheet']}” (są: {', '.join(names[:8])})")
    headers, _ = connect.table(raw, cfg['sheet'], cfg['header_row'])
    present = {h.casefold() for h in headers if h}
    missing = [h for h in cfg['columns'] if h.casefold() not in present]
    if missing:
        hints = []
        for h in missing:
            close = difflib.get_close_matches(h, [x for x in headers if x], n=1, cutoff=0.6)
            hints.append(f'„{h}”' + (f' → podobna: „{close[0]}”' if close else ''))
        raise SourceError('STRUCTURE_CHANGED', 'brak kolumn: ' + '; '.join(hints))


def status(conn_ctl, source_id: str) -> dict | None:
    keys = ('attempted_at', 'succeeded_at', 'outcome', 'code', 'detail', 'sha', 'version', 'size', 'deferred_since', 'deferrals')
    row = conn_ctl.execute(f'SELECT {", ".join(keys)} FROM source_status WHERE source_id = ?', (source_id,)).fetchone()
    return dict(zip(keys, row)) if row else None


def _set_status(conn_ctl, source_id: str, now: datetime, outcome: str, code: str = '', detail: str = '', fetched: Fetched | None = None,
                deferred_since: str = '', deferrals: int = 0) -> None:
    stamp = store.utc_stamp(now)
    prev = status(conn_ctl, source_id) or {}
    ok = outcome in ('OK', 'UNCHANGED')
    conn_ctl.execute('INSERT INTO source_status (source_id, attempted_at, succeeded_at, outcome, code, detail, sha, version, size, deferred_since, '
                     'deferrals) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT (source_id) DO UPDATE SET attempted_at = excluded.attempted_at, '
                     'succeeded_at = excluded.succeeded_at, outcome = excluded.outcome, code = excluded.code, detail = excluded.detail, '
                     'sha = excluded.sha, version = excluded.version, size = excluded.size, deferred_since = excluded.deferred_since, '
                     'deferrals = excluded.deferrals',
                     (source_id, stamp, stamp if ok else prev.get('succeeded_at', ''), outcome, code, detail[:300],
                      fetched.sha if fetched else prev.get('sha', ''), fetched.version if fetched else prev.get('version', ''),
                      fetched.size if fetched else prev.get('size', 0), deferred_since, deferrals))


def due(conn_ctl, src: dict, now: datetime) -> bool:
    """Refresh interval per source (0 = every run of the refresh job); deferred reads are retried every run."""
    st = status(conn_ctl, src['source_id'])
    if not st or not src.get('refresh_minutes') or st['outcome'] == 'DEFERRED':
        return True
    return datetime.fromisoformat(st['attempted_at'].replace('Z', '+00:00')) + timedelta(minutes=src['refresh_minutes']) <= now


def refresh(conn_ctl, conn_data, root: Path, src: dict, as_of, now: datetime, workflow: dict | None, entry: dict | None,
            environ=None, reader=None, transport=None) -> dict:
    """Fetch -> structure check -> ingest (identical content = UNCHANGED, no new snapshot) with the deferral policy."""
    sid, pid = src['source_id'], src['project_id']
    prev = status(conn_ctl, sid) or {}
    try:
        if not src.get('config'):
            raise SourceError('NOT_CONFIGURED', 'brak zatwierdzonego mapowania — użyj kreatora importu')
        fetched = fetch(conn_ctl, root, src, environ, reader, transport)
        structure_check(fetched.raw, src['config'], src['type'])
    except SourceError as exc:
        if exc.code in TRANSIENT:
            since = prev.get('deferred_since') or store.utc_stamp(now)
            count = int(prev.get('deferrals') or 0) + 1 if prev.get('outcome') == 'DEFERRED' else 1
            started = datetime.fromisoformat(since.replace('Z', '+00:00'))
            if count < MAX_DEFERRALS and now - started < MAX_DEFER_TIME:
                _set_status(conn_ctl, sid, now, 'DEFERRED', exc.code, exc.message, deferred_since=since, deferrals=count)
                return {'outcome': 'DEFERRED', 'error_code': exc.code, 'detail': exc.message}
        store.record_source_failure(conn_data, pid, sid, exc.code, as_of, now, workflow)
        _set_status(conn_ctl, sid, now, 'FAILED', exc.code, exc.message)
        return {'outcome': 'FAILED', 'error_code': exc.code, 'detail': exc.message}
    result = connect.ingest(conn_data, root, src, as_of, now, workflow, entry, raw=fetched.raw)
    if result['outcome'] == 'FAILED':
        _set_status(conn_ctl, sid, now, 'FAILED', result.get('error_code', ''), CODES.get(result.get('error_code', ''), ''), fetched)
        return result
    _set_status(conn_ctl, sid, now, 'UNCHANGED' if result['outcome'] == 'UNCHANGED' else 'OK', '', fetched.note, fetched)
    return {**result, 'detail': fetched.note}
