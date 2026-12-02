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
from datetime import datetime, timedelta, timezone
from pathlib import Path, PureWindowsPath

from . import connect, control, graph, retry, secret_store, store
from .ai import service as ai_service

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
              'updated_at', 'updated_by', 'secret_fingerprint')
# L06: a token proves valid credentials only — access to a site, a library and a file is verified per source
GRAPH_STATES = {'NOT_CONFIGURED': 'nieskonfigurowana', 'DISABLED': 'wyłączona', 'READY_TO_TEST': 'gotowa do testu',
                'CREDENTIALS_OK': 'poświadczenia poprawne', 'ERROR': 'błąd', 'NO_PERMISSION': 'odmowa dostępu'}
ACCESS_LEVELS = {'UNVERIFIED': 'dostęp niezweryfikowany', 'SITE': 'dostęp do witryny zweryfikowany',
                 'LIBRARY': 'dostęp do biblioteki zweryfikowany', 'SOURCE': 'dostęp do źródła zweryfikowany', 'DENIED': 'odmowa dostępu',
                 'ERROR': 'błąd'}


def real_clock() -> datetime:
    """Real UTC time for deferrals and retry times (L07) — independent of the business/demo clock."""
    return datetime.now(timezone.utc)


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
    reader = reader or secret_store._windows_read
    secret = secret_store.status('graph', environ, reader)
    out = {'secret': secret, 'checked_at': s['connection_checked_at'], 'detail': ''}

    def done(code, detail=''):
        return {**out, 'code': code, 'state': GRAPH_STATES[code], 'detail': detail}
    if not s['tenant_id'] or not s['client_id'] or not secret['present']:
        return done('NOT_CONFIGURED', 'identyfikatory aplikacji lub sekret klienta')
    if not s['enabled']:
        return done('DISABLED')
    current = secret_store.get('graph', environ, reader)[0]
    if s['connection_hash'] != _graph_hash(s, secret['source']) or not s['connection_state'] \
            or not ai_service.fingerprint_matches(s['secret_fingerprint'], current):
        return done('READY_TO_TEST', 'poświadczenia nie zostały zweryfikowane dla bieżącej konfiguracji i sekretu')
    if s['connection_state'] == 'OK':
        return done('CREDENTIALS_OK', s['connection_detail'])
    return done('NO_PERMISSION' if s['connection_state'] == 'ACCESS_DENIED' else 'ERROR', CODES.get(s['connection_state'], s['connection_state']))


def _graph_client(conn_ctl, environ=None, reader=None, transport=None) -> graph.GraphClient:
    s = graph_settings(conn_ctl)
    secret, _ = secret_store.get('graph', environ, reader or secret_store._windows_read)
    if secret is None:
        raise SourceError('GRAPH_DISABLED', 'brak sekretu klienta')
    return graph.GraphClient(graph.GraphConfig(s['tenant_id'], s['client_id']), secret, transport)


def test_graph(conn_ctl, actor: dict, now: datetime, environ=None, reader=None) -> dict:
    """Deliberate administrator test of the CREDENTIALS only (an app token). Reads no company data and is not proof of
    access to any site or file — that is verified per source (`verify_access`)."""
    control.require_admin(actor)
    s = graph_settings(conn_ctl)
    secret, source = secret_store.get('graph', environ, reader or secret_store._windows_read)
    try:
        with _graph_client(conn_ctl, environ, reader) as client:
            client.token()
        outcome, detail = 'OK', 'token aplikacji uzyskany — dostęp do witryn i plików weryfikowany osobno dla każdego źródła'
    except (graph.GraphError, SourceError) as exc:
        outcome, detail = exc.code if exc.code in CODES else 'GRAPH_ERROR', CODES.get(exc.code, exc.code)
    with control._tx(conn_ctl, actor):
        conn_ctl.execute('UPDATE graph_settings SET connection_state = ?, connection_hash = ?, connection_checked_at = ?, connection_detail = ?, '
                         'secret_fingerprint = ? WHERE id = 1', (outcome, _graph_hash(s, source), store.utc_stamp(now), detail[:200],
                                                                  ai_service.fingerprint(secret)))
        control.audit(conn_ctl, actor, 'GRAPH_CONNECTION_TEST', new={'outcome': outcome})
    return graph_state(conn_ctl, environ, reader)


def _location_hash(src: dict) -> str:
    return hashlib.sha256(json.dumps([src.get('location_kind'), src.get('location')], sort_keys=True).encode()).hexdigest()[:16]


def access(conn_ctl, src: dict) -> dict:
    """Verified access level of a SharePoint source, valid only for the location it verified."""
    row = conn_ctl.execute('SELECT level, failed_at, code, checked_at, location_hash FROM source_access WHERE source_id = ?',
                           (src['source_id'],)).fetchone()
    if row is None or row[4] != _location_hash(src):
        return {'level': 'UNVERIFIED', 'label': ACCESS_LEVELS['UNVERIFIED'], 'failed_at': '', 'code': '', 'checked_at': ''}
    return {'level': row[0], 'label': ACCESS_LEVELS[row[0]], 'failed_at': row[1], 'code': row[2], 'checked_at': row[3]}


def _set_access(conn_ctl, src: dict, level: str, failed_at: str = '', code: str = '', observation: int | None = None) -> None:
    """A02: like the source status, an access level from an older observation never overwrites a newer one; an
    administrator's manual verification (no observation) applies at the current observation."""
    obs = observation if observation is not None else _current_observation(conn_ctl, 'source_access', src['source_id'])
    conn_ctl.execute('INSERT INTO source_access (source_id, level, failed_at, code, checked_at, location_hash, observation) VALUES (?, ?, ?, ?, ?, ?, ?) '
                     'ON CONFLICT (source_id) DO UPDATE SET level = excluded.level, failed_at = excluded.failed_at, code = excluded.code, '
                     'checked_at = excluded.checked_at, location_hash = excluded.location_hash, observation = excluded.observation '
                     'WHERE excluded.observation >= source_access.observation',
                     (src['source_id'], level, failed_at, code, store.utc_stamp(real_clock()), _location_hash(src), obs))


def verify_access(conn_ctl, actor: dict, source_id: str, now: datetime, environ=None, reader=None) -> dict:
    """Administrator check of one SharePoint source: site, library and the file itself (GET only, no download)."""
    control.require_admin(actor)
    src = connect.source(conn_ctl, source_id)
    if src.get('location_kind') != 'SHAREPOINT':
        raise SourceError('CONFIG_INVALID', 'weryfikacja dostępu dotyczy źródeł SharePoint')
    if graph_state(conn_ctl, environ, reader)['code'] != 'CREDENTIALS_OK':
        raise SourceError('GRAPH_DISABLED', 'najpierw zweryfikuj poświadczenia Microsoft Graph')
    checked, failed_at, code = [], '', ''
    try:
        with _graph_client(conn_ctl, environ, reader) as client:
            checked = client.verify(src['location'])
        level = 'SOURCE'
    except graph.GraphError as exc:
        failed_at, code = exc.level or 'SOURCE', exc.code
        level = 'DENIED' if exc.code in ('ACCESS_DENIED', 'SOURCE_UNAVAILABLE') else 'ERROR'
    with control._tx(conn_ctl, actor):
        _set_access(conn_ctl, src, level, failed_at, code)
        control.audit(conn_ctl, actor, 'SOURCE_ACCESS_VERIFIED', project_id=src['project_id'], target=source_id,
                      new={'level': level, 'failed_at': failed_at, 'code': code})
    return {'level': level, 'checked': checked, 'failed_at': failed_at, 'code': code, 'label': ACCESS_LEVELS[level]}


def read_sharepoint(conn_ctl, location: dict, environ=None, reader=None, transport=None) -> Fetched:
    if graph_state(conn_ctl, environ, reader)['code'] != 'CREDENTIALS_OK':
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
        wait = retry.retry_after_seconds(exc.retry_after_header, real_clock()) if exc.retry_after_header else exc.retry_after
        raise SourceError(exc.code if exc.code in CODES else 'GRAPH_ERROR', exc.detail, wait) from exc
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


STATUS_KEYS = ('attempted_at', 'succeeded_at', 'outcome', 'code', 'detail', 'sha', 'version', 'size', 'deferred_since', 'deferrals',
               'next_retry_at')


def status(conn_ctl, source_id: str) -> dict | None:
    row = conn_ctl.execute(f'SELECT {", ".join(STATUS_KEYS)} FROM source_status WHERE source_id = ?', (source_id,)).fetchone()
    return dict(zip(STATUS_KEYS, row)) if row else None


def _current_observation(conn_ctl, table: str, source_id: str) -> int:
    row = conn_ctl.execute(f'SELECT observation FROM {table} WHERE source_id = ?', (source_id,)).fetchone()
    return row[0] if row else 0


def _set_status(conn_ctl, source_id: str, outcome: str, code: str = '', detail: str = '', fetched: Fetched | None = None,
                deferred_since: str = '', deferrals: int = 0, next_retry_at: str = '', observation: int | None = None) -> None:
    """A02: one statement, applied only when `observation` (reserved before the read, store.begin_observation) is not older
    than the stored one — a late attempt (DEFERRED, FAILED, OK) never overwrites a newer status. The last successful
    read time and the file metadata are carried over inside the statement (no read-modify-write race)."""
    stamp = store.utc_stamp(real_clock())
    ok = outcome in ('OK', 'UNCHANGED')
    obs = observation if observation is not None else _current_observation(conn_ctl, 'source_status', source_id)
    conn_ctl.execute('INSERT INTO source_status (source_id, attempted_at, succeeded_at, outcome, code, detail, sha, version, size, deferred_since, '
                     'deferrals, next_retry_at, observation) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT (source_id) DO UPDATE SET '
                     'attempted_at = excluded.attempted_at, '
                     "succeeded_at = CASE WHEN excluded.outcome IN ('OK', 'UNCHANGED') THEN excluded.attempted_at ELSE source_status.succeeded_at END, "
                     'outcome = excluded.outcome, code = excluded.code, detail = excluded.detail, '
                     "sha = CASE WHEN excluded.sha <> '' THEN excluded.sha ELSE source_status.sha END, "
                     "version = CASE WHEN excluded.sha <> '' THEN excluded.version ELSE source_status.version END, "
                     "size = CASE WHEN excluded.sha <> '' THEN excluded.size ELSE source_status.size END, "
                     'deferred_since = excluded.deferred_since, deferrals = excluded.deferrals, next_retry_at = excluded.next_retry_at, '
                     'observation = excluded.observation WHERE excluded.observation >= source_status.observation',
                     (source_id, stamp, stamp if ok else '', outcome, code, detail[:300], fetched.sha if fetched else '',
                      fetched.version if fetched else '', fetched.size if fetched else 0, deferred_since, deferrals, next_retry_at, obs))


def _when(stamp: str) -> datetime:
    return datetime.fromisoformat(stamp.replace('Z', '+00:00'))


def due(conn_ctl, src: dict, now: datetime | None = None) -> bool:
    """L07: never before a persisted next_retry_at; otherwise the refresh interval (0 = every run). Real clock only."""
    st = status(conn_ctl, src['source_id'])
    clock = real_clock()
    if st and st.get('next_retry_at'):
        return clock >= _when(st['next_retry_at'])
    if not st or not src.get('refresh_minutes') or st['outcome'] == 'DEFERRED':
        return True
    return _when(st['attempted_at']) + timedelta(minutes=src['refresh_minutes']) <= clock


def _defer_or_fail(conn_ctl, conn_data, src: dict, exc: SourceError, as_of, now: datetime, workflow: dict | None, identity: str,
                   observation: int | None = None) -> dict:
    """Transient problems are deferred (at most MAX_DEFERRALS attempts / MAX_DEFER_TIME on the real clock, never before
    Retry-After); everything else — and an exhausted deferral — is a recorded source failure under `identity`."""
    sid, prev, clock = src['source_id'], status(conn_ctl, src['source_id']) or {}, real_clock()
    if exc.code in TRANSIENT:
        since = prev.get('deferred_since') if prev.get('outcome') == 'DEFERRED' and prev.get('deferred_since') else store.utc_stamp(clock)
        count = int(prev.get('deferrals') or 0) + 1 if prev.get('outcome') == 'DEFERRED' else 1
        wait = exc.retry_after or 0
        retry_at = clock + timedelta(seconds=wait)
        if count < MAX_DEFERRALS and clock - _when(since) < MAX_DEFER_TIME and retry_at - _when(since) <= MAX_DEFER_TIME:
            _set_status(conn_ctl, sid, 'DEFERRED', exc.code, exc.message, deferred_since=since, deferrals=count,
                        next_retry_at=store.utc_stamp(retry_at) if wait else '', observation=observation)
            return {'outcome': 'DEFERRED', 'error_code': exc.code, 'detail': exc.message}
    if not store.record_source_failure(conn_data, src['project_id'], identity, exc.code, as_of, now, workflow, observation):
        return {'outcome': 'SUPERSEDED', 'error_code': None, 'detail': ''}  # PF-004: a newer read already decided
    _set_status(conn_ctl, sid, 'FAILED', exc.code, exc.message, observation=observation)
    if exc.code == 'ACCESS_DENIED' and src.get('location_kind') == 'SHAREPOINT':
        _set_access(conn_ctl, src, 'DENIED', 'SOURCE', exc.code, observation=observation)
    return {'outcome': 'FAILED', 'error_code': exc.code, 'detail': exc.message}


def refresh(conn_ctl, conn_data, root: Path, src: dict, as_of, now: datetime, workflow: dict | None, entry: dict | None,
            environ=None, reader=None, transport=None) -> dict:
    """Fetch -> structure check -> ingest (identical content = UNCHANGED, no new snapshot) with the deferral policy.
    PF-004: the observation number is reserved before the fetch, so a slow fetch persisted after a newer one is ignored."""
    observation = store.begin_observation(conn_data, src['project_id'], src['source_id'])
    try:
        if not src.get('config'):
            raise SourceError('NOT_CONFIGURED', 'brak zatwierdzonego mapowania — użyj kreatora importu')
        fetched = fetch(conn_ctl, root, src, environ, reader, transport)
        structure_check(fetched.raw, src['config'], src['type'])
    except SourceError as exc:
        return _defer_or_fail(conn_ctl, conn_data, src, exc, as_of, now, workflow, src['source_id'], observation)
    result = connect.ingest(conn_data, root, src, as_of, now, workflow, entry, raw=fetched.raw, observation=observation)
    if result['outcome'] == 'SUPERSEDED':
        return {**result, 'detail': ''}  # the newer read already set the status
    if result['outcome'] == 'FAILED':
        _set_status(conn_ctl, src['source_id'], 'FAILED', result.get('error_code', ''), CODES.get(result.get('error_code', ''), ''), fetched,
                    observation=observation)
        return result
    _set_status(conn_ctl, src['source_id'], 'UNCHANGED' if result['outcome'] == 'UNCHANGED' else 'OK', '', fetched.note, fetched,
                observation=observation)
    if src.get('location_kind') == 'SHAREPOINT':
        _set_access(conn_ctl, src, 'SOURCE', observation=observation)  # a complete successful read proves access to this file
    return {**result, 'detail': fetched.note}


def refresh_primary(conn_ctl, conn_data, root: Path, src: dict, as_of, now: datetime, entry: dict | None,
                    environ=None, reader=None, transport=None) -> dict:
    """L09: the primary Tasks workbook from any location through the SAME P00/P02 import (`store.ingest_project`).
    The source identity stays the registry path (`src['path']`), so history, public facts and reports continue and an
    identical workbook from a new location is UNCHANGED (no new snapshot, no events)."""
    pid = src['project_id']
    workflow = (entry or {}).get('workflow')
    if (src.get('location_kind') or 'LOCAL') == 'LOCAL':
        result = store.ingest_project(conn_data, root, pid, as_of, now)
    else:
        observation = store.begin_observation(conn_data, pid, src['path'])  # PF-004: before the (slow) fetch
        try:
            fetched = fetch(conn_ctl, root, src, environ, reader, transport)
        except SourceError as exc:
            return {**_defer_or_fail(conn_ctl, conn_data, src, exc, as_of, now, workflow, src['path'], observation), 'source_id': src['path']}
        result = store.ingest_project(conn_data, root, pid, as_of, now, raw=fetched.raw, observation=observation)
        if result['outcome'] == 'SUPERSEDED':
            return result
        if result['outcome'] != 'FAILED':
            _set_status(conn_ctl, src['source_id'], 'UNCHANGED' if result['outcome'] == 'UNCHANGED' else 'OK', '', fetched.note, fetched,
                        observation=observation)
            if src.get('location_kind') == 'SHAREPOINT':
                _set_access(conn_ctl, src, 'SOURCE', observation=observation)
            return result
    if result['outcome'] == 'FAILED':
        _set_status(conn_ctl, src['source_id'], 'FAILED', result.get('error_code') or '', result.get('error_code') or '',
                    observation=result.get('observation'))
    elif result['outcome'] == 'SUPERSEDED':
        pass
    elif src.get('location_kind', 'LOCAL') == 'LOCAL':
        _set_status(conn_ctl, src['source_id'], 'UNCHANGED' if result['outcome'] == 'UNCHANGED' else 'OK', observation=result.get('observation'))
    return result
