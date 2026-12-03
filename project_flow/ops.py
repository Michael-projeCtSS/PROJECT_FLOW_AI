"""ProjectFlow Operations (Sprint 08 / ETAP F): persistent LOCAL mode, first run, configuration, backups, consistent
restore, retention, log rotation, diagnostics. CLI: python -m project_flow.ops {init,diagnose,backup,verify,restore,retention}

Modes: DEMO (ephemeral synthetic session, start_demo.ps1), LOCAL (persistent, 127.0.0.1, start_local.ps1), TEST (like
LOCAL in its own home, marked in the UI), PRODUCTION (refused until a separate security audit and IT approval).

Home layout (default %LOCALAPPDATA%\\ProjectFlowAI, or PROJECTFLOW_HOME / --home):
  config.json        non-secret settings (validated: no secret-like keys, loopback host only)
  data/              data.sqlite (business data) + control.sqlite (users, projects, configuration, audit)
  projects/          the application's own source files (workbooks, upload copies) — the registry root
  backups/           pf-backup-<UTC>.zip (both databases + config + projects/, manifest with SHA-256)
  logs/              projectflow.log (rotating)

Backup: both databases are frozen together (BEGIN IMMEDIATE on both, then the SQLite online backup API), so the pair is
consistent; written to *.part and renamed only when complete. Secrets are never in the databases or the config, so a
backup contains none — keys stay in the Windows Credential Manager / environment and must be present on the target.
Restore (application stopped): verify the archive (paths, SHA-256, schema not newer than the code, integrity check),
stage it, take a PRE_RESTORE backup, then swap data/, projects/ and config.json under a journal. An interrupted swap is
completed (rolled forward from the verified staging) by `recover_restore` before anything opens the databases. After a
restore every session is invalidated.
"""
from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import logging
import logging.handlers
import os
import re
import secrets
import shutil
import sqlite3
import sys
import tempfile
import threading
import time
import zipfile
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

MODES = ('DEMO', 'LOCAL', 'TEST', 'PRODUCTION')
LOOPBACK = ('127.0.0.1', 'localhost', '::1')
DEFAULTS = {'mode': 'LOCAL', 'host': '127.0.0.1', 'port': 8765, 'scheduler_thread': False, 'auto_backup_hours': 24, 'backup_keep': 10,
            'retention_days_logs': 365, 'log_max_bytes': 1_000_000, 'log_backups': 5}
SECRET_KEY = re.compile(r'secret|password|passwd|token|api[_-]?key|credential|hasło|haslo', re.I)
SWAP_ITEMS = ('data', 'projects', 'config.json')
FORMAT = 1
LOG = logging.getLogger('project_flow.ops')

clock = lambda: datetime.now(timezone.utc)  # noqa: E731 - real clock; replaced in tests


class OpsError(RuntimeError):
    """User-facing (Polish) operations problem."""


@dataclass(frozen=True)
class Layout:
    home: Path

    @property
    def config(self) -> Path:
        return self.home / 'config.json'

    @property
    def data_dir(self) -> Path:
        return self.home / 'data'

    @property
    def data_db(self) -> Path:
        return self.data_dir / 'data.sqlite'

    @property
    def auth_db(self) -> Path:
        return self.data_dir / 'control.sqlite'

    @property
    def root(self) -> Path:
        """The application root (registry root): the directory that CONTAINS projects/ — source paths are
        `projects/<code>/...` relative to it, exactly as in the demo workspace."""
        return self.home

    @property
    def projects(self) -> Path:
        return self.home / 'projects'

    @property
    def backups(self) -> Path:
        return self.home / 'backups'

    @property
    def logs(self) -> Path:
        return self.home / 'logs'

    @property
    def journal(self) -> Path:
        return self.home / 'restore.journal.json'

    @property
    def lock(self) -> Path:
        return self.home / 'app.lock'


def default_home() -> Path:
    if os.environ.get('PROJECTFLOW_HOME'):
        return Path(os.environ['PROJECTFLOW_HOME'])
    base = os.environ.get('LOCALAPPDATA')
    return Path(base) / 'ProjectFlowAI' if base else Path.home() / '.projectflow'


def _stamp(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).strftime('%Y%m%dT%H%M%SZ')


def _atomic_write(path: Path, text: str) -> None:
    tmp = path.with_name(path.name + f'.{secrets.token_hex(4)}.tmp')
    tmp.write_text(text, encoding='utf-8')
    for attempt in range(40):  # A05: on Windows the target cannot be replaced while a backup is reading it — wait
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            if attempt == 39:
                tmp.unlink(missing_ok=True)
                raise
            time.sleep(0.05)


def expected_versions() -> dict:
    from . import store
    from .web import auth
    return {'data': len(store.MIGRATIONS), 'control': len(auth.MIGRATIONS) + 1}


def db_version(path: Path) -> int:
    if not path.exists():
        return 0
    conn = sqlite3.connect(f'file:{path.as_posix()}?mode=ro', uri=True)
    try:
        return conn.execute('PRAGMA user_version').fetchone()[0]
    finally:
        conn.close()


# --- configuration ------------------------------------------------------------------------------------------------

def _no_secrets(value, where='config') -> None:
    if isinstance(value, dict):
        for k, v in value.items():
            if SECRET_KEY.search(str(k)):
                raise OpsError(f'Konfiguracja nie może zawierać sekretów ({where}.{k}) — klucze trzymaj w Menedżerze poświadczeń Windows.')
            _no_secrets(v, f'{where}.{k}')
    elif isinstance(value, list):
        for v in value:
            _no_secrets(v, where)


def validate_config(cfg: dict) -> dict:
    out = {**DEFAULTS, **cfg}
    _no_secrets(cfg)
    if out['mode'] not in MODES or out['mode'] == 'DEMO':
        raise OpsError('Tryb w config.json: LOCAL albo TEST (DEMO uruchamia start_demo.ps1).')
    if out['mode'] == 'PRODUCTION':
        raise OpsError('Tryb PRODUCTION jest zablokowany do czasu odrębnego audytu bezpieczeństwa i zgody działu IT.')
    if out['host'] not in LOOPBACK:
        raise OpsError('Tryb LOCAL/TEST nasłuchuje wyłącznie na 127.0.0.1 — udostępnienie w sieci firmowej wymaga audytu.')
    for key, low, high in (('port', 1024, 65535), ('auto_backup_hours', 0, 24 * 30), ('backup_keep', 1, 365), ('retention_days_logs', 30, 3650),
                           ('log_max_bytes', 100_000, 100_000_000), ('log_backups', 1, 50)):
        if not isinstance(out[key], int) or isinstance(out[key], bool) or not low <= out[key] <= high:
            raise OpsError(f'config.json: {key} poza zakresem {low}–{high}.')
    if not isinstance(out['scheduler_thread'], bool):
        raise OpsError('config.json: scheduler_thread musi być true albo false.')
    return out


def load_config(lay: Layout) -> dict:
    try:
        raw = json.loads(lay.config.read_text(encoding='utf-8'))
    except FileNotFoundError as exc:
        raise OpsError(f'Brak {lay.config} — uruchom najpierw inicjalizację (start_local.ps1).') from exc
    except ValueError as exc:
        raise OpsError('config.json nie jest poprawnym JSON.') from exc
    return validate_config(raw)


def init_home(home: Path, mode: str = 'LOCAL') -> Layout:
    lay = Layout(Path(home))
    for d in (lay.home, lay.data_dir, lay.projects, lay.backups, lay.logs):
        d.mkdir(parents=True, exist_ok=True)
    if not lay.config.exists():
        validate_config({'mode': mode})
        _atomic_write(lay.config, json.dumps({'mode': mode, 'instance_id': secrets.token_hex(8), 'created_at': clock().isoformat(),
                                              **{k: v for k, v in DEFAULTS.items() if k != 'mode'}}, indent=2, ensure_ascii=False))
    return lay


def setup_logging(lay: Layout, cfg: dict) -> logging.Logger:
    """Rotating application log (no message bodies, no secrets, minimal personal data)."""
    logger = logging.getLogger('project_flow')
    target = os.path.abspath(str(lay.logs / 'projectflow.log'))
    for h in list(logger.handlers):  # one handler per log file, with the current limits
        if isinstance(h, logging.handlers.RotatingFileHandler) and h.baseFilename == target                 and (h.maxBytes, h.backupCount) != (cfg['log_max_bytes'], cfg['log_backups']):
            logger.removeHandler(h)
            h.close()
    if not any(isinstance(h, logging.handlers.RotatingFileHandler) and h.baseFilename == target for h in logger.handlers):
        handler = logging.handlers.RotatingFileHandler(target, maxBytes=cfg['log_max_bytes'], backupCount=cfg['log_backups'], encoding='utf-8')
        handler.setFormatter(logging.Formatter('%(asctime)s %(levelname)s %(name)s %(message)s'))
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)
    return logger


# --- running-instance lock ---------------------------------------------------------------------------------------

def _pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if sys.platform == 'win32':
        import ctypes
        handle = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return False
        ctypes.windll.kernel32.CloseHandle(handle)
        return True
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def running(lay: Layout) -> bool:
    try:
        return _pid_alive(int(lay.lock.read_text(encoding='utf-8').strip() or 0))
    except (FileNotFoundError, ValueError):
        return False


def mark_running(lay: Layout) -> None:
    if running(lay):
        raise OpsError('Aplikacja w tym katalogu już działa (app.lock).')
    _atomic_write(lay.lock, str(os.getpid()))


# --- PF-007: one inter-process lock per home ---------------------------------------------------------------------------
# An OS file lock (msvcrt on Windows, flock elsewhere) on home/home.lock, held by the LOCAL application for its whole
# lifetime and by maintenance operations (start-up preparation with restore recovery and migrations, restore). Re-entrant
# within the process; released only by the owning process — or by the OS when that process dies, so the next process
# takes over and completes an interrupted restore journal. app.lock (PID) stays for diagnostics only.
_HELD: dict[str, list] = {}
_HELD_GUARD = threading.Lock()
BUSY = ('Katalog danych jest używany przez inny proces ProjectFlow (uruchomiona aplikacja, odtwarzanie lub migracja) — '
        'zatrzymaj go i spróbuj ponownie.')


def _os_lock(handle) -> None:
    if sys.platform == 'win32':
        import msvcrt
        handle.seek(0)
        msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
    else:
        import fcntl
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)


def _os_unlock(handle) -> None:
    if sys.platform == 'win32':
        import msvcrt
        handle.seek(0)
        msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
    else:
        import fcntl
        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def acquire_home(lay: Layout) -> None:
    """Take the home lock without waiting (OpsError when another process holds it)."""
    key = str(Path(lay.home).resolve())
    with _HELD_GUARD:
        if key in _HELD:
            _HELD[key][1] += 1
            return
        Path(lay.home).mkdir(parents=True, exist_ok=True)
        handle = open(Path(lay.home) / 'home.lock', 'a+b')  # noqa: SIM115 - kept open while the lock is held
        try:
            _os_lock(handle)
        except OSError as exc:
            handle.close()
            raise OpsError(BUSY) from exc
        _HELD[key] = [handle, 1]


def release_home(lay: Layout) -> None:
    key = str(Path(lay.home).resolve())
    with _HELD_GUARD:
        held = _HELD.get(key)
        if held is None:
            return
        held[1] -= 1
        if held[1] == 0:
            del _HELD[key]
            try:
                _os_unlock(held[0])
            finally:
                held[0].close()


def holds_home(lay: Layout) -> bool:
    return str(Path(lay.home).resolve()) in _HELD


@contextlib.contextmanager
def home_lock(lay: Layout):
    acquire_home(lay)
    try:
        yield
    finally:
        release_home(lay)


# --- backup -----------------------------------------------------------------------------------------------------

def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def _newest_first(lay: Layout) -> list[Path]:
    """Published archives, newest first: the creation stamp in the name, then the file time (same-second backups)."""
    def order(p: Path):
        try:
            return p.name.split('-')[2], p.stat().st_mtime_ns
        except (IndexError, FileNotFoundError):
            return '', 0
    return sorted(lay.backups.glob('pf-backup-*.zip'), key=order, reverse=True)


def backups(lay: Layout) -> list[dict]:
    out = []
    for p in _newest_first(lay):
        out.append({'name': p.name, 'size': p.stat().st_size, 'created': p.stem.removeprefix('pf-backup-').split('-')[0]})
    return out


def backup(lay: Layout, reason: str = 'MANUAL', keep: int | None = None) -> Path:
    """Consistent backup of both databases (frozen together), the config and projects/; atomic, verified manifest."""
    if lay.journal.exists() and not holds_home(lay):
        raise OpsError('Trwa odtwarzanie kopii w tym katalogu — kopia zapasowa wstrzymana do jego zakończenia.')
    now = clock()
    lay.backups.mkdir(parents=True, exist_ok=True)
    cleanup_partial(lay)
    work = lay.backups / f'.work-{_stamp(now)}-{secrets.token_hex(3)}'
    work.mkdir()
    try:
        # holders take the write lock on BOTH databases (writers wait, readers continue) so the pair is one consistent
        # moment; the copy reads through separate connections — SQLite's backup API cannot read through a connection
        # that is itself writing (SQLITE_LOCKED)
        holders = [sqlite3.connect(p, isolation_level=None, timeout=30) for p in (lay.data_db, lay.auth_db)]
        sources = [sqlite3.connect(p, isolation_level=None, timeout=30) for p in (lay.data_db, lay.auth_db)]
        try:
            for h in holders:
                h.execute('BEGIN IMMEDIATE')
            for s, name in zip(sources, ('data.sqlite', 'control.sqlite')):
                dst = sqlite3.connect(work / name)
                try:
                    s.backup(dst)
                finally:
                    dst.close()
            versions = {'data': sources[0].execute('PRAGMA user_version').fetchone()[0],
                        'control': sources[1].execute('PRAGMA user_version').fetchone()[0]}
        finally:
            for h in holders:
                if h.in_transaction:
                    h.execute('ROLLBACK')
                h.close()
            for s in sources:
                s.close()
        # PF-005: every live file is read ONCE into the work directory and hashed while it is copied — the archive is
        # packed only from these stable copies, so the manifest describes exactly the stored bytes
        digests = {'data/data.sqlite': _sha256(work / 'data.sqlite'), 'data/control.sqlite': _sha256(work / 'control.sqlite')}
        files = {'data/data.sqlite': work / 'data.sqlite', 'data/control.sqlite': work / 'control.sqlite'}
        live = []
        if lay.config.exists():
            live.append(('config.json', lay.config))
        for path in sorted(lay.projects.rglob('*')) if lay.projects.exists() else []:
            if path.is_file() and not path.is_symlink():
                live.append(('projects/' + path.relative_to(lay.projects).as_posix(), path))
        for name, path in live:
            copy = work / 'files' / name
            digests[name] = _stable_copy(path, copy, name)
            files[name] = copy
        if 'config.json' in files:  # A05: the secret check reads the stored copy — the very version in the archive
            _no_secrets(json.loads(files['config.json'].read_text(encoding='utf-8')))
        from .web.admin import APP_VERSION
        manifest = {'format': FORMAT, 'app_version': APP_VERSION, 'created_at': now.isoformat(), 'reason': reason[:40], 'schema': versions,
                    'files': digests,
                    'excluded': ['klucze API i sekret klienta Graph (Menedżer poświadczeń Windows / zmienne środowiskowe)',
                                 'źródła sieciowe i SharePoint (tylko odczyt, poza aplikacją)', 'sesje (unieważniane po odtworzeniu)']}
        # PF-005: the usual name is deterministic (pf-backup-<UTC>-<reason>.zip); a backup made in the same second gets
        # -2-, -3-, ... before the reason — claimed by creating the .part exclusively, so two attempts never share a file
        label = re.sub(r'[^a-z0-9_]', '', reason.lower())[:20]
        for n in range(1, 1000):
            target = lay.backups / (f'pf-backup-{_stamp(now)}-{label}.zip' if n == 1 else f'pf-backup-{_stamp(now)}-{n}-{label}.zip')
            part = target.with_name(target.name + '.part')
            if target.exists():
                continue
            try:
                part.open('xb').close()
                break
            except FileExistsError:
                continue
        else:
            raise OpsError('Zbyt wiele kopii zapasowych w tej samej sekundzie — ponów za chwilę.')
        try:
            with zipfile.ZipFile(part, 'w', compression=zipfile.ZIP_DEFLATED) as archive:  # our own claimed .part
                for name, path in files.items():
                    archive.write(path, name)
                archive.writestr('manifest.json', json.dumps(manifest, indent=2, ensure_ascii=False))
            try:
                verify_backup(part)  # PF-005: never publish an archive that does not verify
            except OpsError as exc:
                raise OpsError(f'Kopia nie przeszła weryfikacji przed publikacją ({exc}) — poprzednie kopie bez zmian.') from exc
            os.replace(part, target)  # only a complete, verified archive ever has the .zip name
        finally:
            part.unlink(missing_ok=True)  # a failed or interrupted attempt leaves no .part behind
    finally:
        shutil.rmtree(work, ignore_errors=True)
    keep = max(1, keep if keep is not None else _keep(lay))
    for old in _newest_first(lay)[keep:]:  # retention only after a verified publish
        if not any(tag in old.name for tag in ('-pre_restore', '-pre_upgrade', '-pre_rollback')) and old != target:  # recovery points stay
            old.unlink(missing_ok=True)
    LOG.info('backup created %s (%s)', target.name, reason)
    return target


STABLE_READ_ATTEMPTS = 3
STABLE_READ_PAUSE = 0.05  # seconds, growing with each retry
STALE_PARTIAL_SECONDS = 3600


def _stable_copy(src: Path, dst: Path, name: str) -> str:
    """One read of a live file into `dst`, hashing exactly the bytes written. The file must not change while it is read
    (size and modification time before == after, copy complete); retried, then a clear error instead of a torn copy."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    locked = False
    for attempt in range(STABLE_READ_ATTEMPTS):
        if attempt:
            time.sleep(STABLE_READ_PAUSE * attempt)  # give a writer the time to finish its save
        try:
            before = src.stat()
            h = hashlib.sha256()
            with src.open('rb') as fin, dst.open('wb') as fout:
                for chunk in iter(lambda: fin.read(1 << 20), b''):
                    h.update(chunk)
                    fout.write(chunk)
            after = src.stat()
        except FileNotFoundError as exc:
            raise OpsError(f'Plik {name} zniknął podczas tworzenia kopii — ponów kopię.') from exc
        except PermissionError:  # Windows: the file is being replaced (or held by another program) right now — retried
            locked = True
            continue
        if (before.st_size, before.st_mtime_ns) == (after.st_size, after.st_mtime_ns) == (dst.stat().st_size, after.st_mtime_ns):
            return h.hexdigest()
    hint = ' lub był zablokowany przez inny program' if locked else ''
    raise OpsError(f'Plik {name} zmieniał się podczas tworzenia kopii{hint} — ponów kopię, gdy zapis się zakończy.')


def cleanup_partial(lay: Layout) -> int:
    """Remove leftovers of interrupted backups (.part archives, .work- directories) older than an hour (file time,
    real clock) — never an attempt that may still be running."""
    limit = time.time() - STALE_PARTIAL_SECONDS
    removed = 0
    for path in list(lay.backups.glob('*.zip.part')) + list(lay.backups.glob('.work-*')) if lay.backups.exists() else []:
        try:
            if path.stat().st_mtime < limit:
                shutil.rmtree(path) if path.is_dir() else path.unlink()
                removed += 1
        except FileNotFoundError:
            continue
    return removed


def _keep(lay: Layout) -> int:
    try:
        return load_config(lay)['backup_keep']
    except OpsError:
        return DEFAULTS['backup_keep']


def _safe_name(name: str) -> bool:
    parts = name.split('/')
    return bool(name) and not name.startswith('/') and '\\' not in name and ':' not in name and not any(p in ('', '.', '..') for p in parts) \
        and (name in ('manifest.json', 'config.json') or parts[0] in ('data', 'projects'))


# PF-012: resource budget of an archive check (module values; tests lower them). Members are streamed in CHUNK-sized
# pieces — memory does not grow with the archive — and the budget is enforced before anything is unpacked or swapped.
CHUNK = 1 << 20
MAX_MEMBERS = 20_000
MAX_MANIFEST_BYTES = 4 << 20
MAX_MEMBER_BYTES = 4 << 30
MAX_TOTAL_BYTES = 16 << 30
REQUIRED = ('data/data.sqlite', 'data/control.sqlite')
SHA256_HEX = re.compile(r'[0-9a-f]{64}')


def _manifest_ok(manifest) -> bool:
    """Schema of manifest.json written by backup()."""
    if not isinstance(manifest, dict) or manifest.get('format') != FORMAT:
        return False
    schema, files = manifest.get('schema'), manifest.get('files')
    return (isinstance(schema, dict) and set(schema) == {'data', 'control'}
            and all(isinstance(v, int) and not isinstance(v, bool) and v >= 0 for v in schema.values())
            and isinstance(files, dict) and all(isinstance(k, str) and isinstance(v, str) and SHA256_HEX.fullmatch(v) for k, v in files.items())
            and all(isinstance(manifest.get(k, ''), str) for k in ('app_version', 'created_at', 'reason'))
            and isinstance(manifest.get('excluded', []), list))


def _stream(archive: zipfile.ZipFile, info: zipfile.ZipInfo, sink=None) -> str:
    """SHA-256 of one member read in CHUNK pieces (optionally written to `sink`); never more than its declared size."""
    h, total = hashlib.sha256(), 0
    with archive.open(info) as member:
        for chunk in iter(lambda: member.read(CHUNK), b''):
            total += len(chunk)
            if total > info.file_size or total > MAX_MEMBER_BYTES:
                raise OpsError(f'Element {info.filename} przekracza zadeklarowany rozmiar lub limit kopii.')
            h.update(chunk)
            if sink is not None:
                sink.write(chunk)
    return h.hexdigest()


def _checked_members(archive: zipfile.ZipFile) -> tuple[dict, dict[str, zipfile.ZipInfo]]:
    """Structure, budget and manifest contract of an open archive (no member is hashed yet)."""
    infos = archive.infolist()
    names = [i.filename for i in infos]
    if len(infos) > MAX_MEMBERS:
        raise OpsError(f'Kopia ma więcej niż {MAX_MEMBERS} elementów — odrzucona przed rozpakowaniem.')
    if len(set(names)) != len(names):
        raise OpsError('Kopia zawiera zduplikowane nazwy elementów — odrzucona.')
    if 'manifest.json' not in names or any(not _safe_name(n) or i.is_dir() for n, i in zip(names, infos)):
        raise OpsError('Kopia zawiera niedozwolone ścieżki lub nie ma manifestu.')
    by_name = {i.filename: i for i in infos}
    if by_name['manifest.json'].file_size > MAX_MANIFEST_BYTES:
        raise OpsError('Manifest kopii przekracza dopuszczalny rozmiar.')
    total = sum(i.file_size for i in infos)
    if total > MAX_TOTAL_BYTES or any(i.file_size > MAX_MEMBER_BYTES for i in infos):
        raise OpsError('Kopia przekracza dopuszczalny rozmiar po rozpakowaniu — odrzucona przed rozpakowaniem.')
    try:
        manifest = json.loads(archive.read('manifest.json'))
    except (ValueError, UnicodeDecodeError) as exc:
        raise OpsError('Nieznany format kopii lub manifest niezgodny z zawartością.') from exc
    if not _manifest_ok(manifest) or set(manifest['files']) != set(names) - {'manifest.json'} \
            or any(r not in manifest['files'] for r in REQUIRED):
        raise OpsError('Nieznany format kopii lub manifest niezgodny z zawartością.')
    expected = expected_versions()
    if manifest['schema']['data'] > expected['data'] or manifest['schema']['control'] > expected['control']:
        raise OpsError('Kopia pochodzi z nowszej wersji aplikacji — zaktualizuj aplikację przed odtworzeniem.')
    return manifest, by_name


def verify_backup(path: Path) -> dict:
    """Archive paths (no traversal), unique names, manifest schema and required files, resource budget, SHA-256 of
    every member (streamed — bounded memory), format and schema compatibility (PF-012) — and (A05) the CONTENT of both
    databases: matching hashes only prove the bytes are the ones the manifest names, so each database is unpacked while
    it is hashed and must pass PRAGMA integrity_check and foreign_key_check, with user_version equal to the manifest."""
    try:
        archive = zipfile.ZipFile(path)
    except (OSError, zipfile.BadZipFile) as exc:
        raise OpsError('Plik nie jest poprawną kopią zapasową (ZIP).') from exc
    with archive, tempfile.TemporaryDirectory(prefix='.verify-', dir=Path(path).parent) as scratch:
        manifest, infos = _checked_members(archive)
        for name, digest in manifest['files'].items():
            try:
                if name in REQUIRED:
                    with (Path(scratch) / Path(name).name).open('wb') as sink:
                        actual = _stream(archive, infos[name], sink)
                else:
                    actual = _stream(archive, infos[name])
            except (zipfile.BadZipFile, OSError, EOFError) as exc:
                raise OpsError(f'Element {name} jest uszkodzony — kopia odrzucona.') from exc
            if actual != digest:
                raise OpsError(f'Suma kontrolna niezgodna: {name} — kopia uszkodzona.')
        for name, key in (('data/data.sqlite', 'data'), ('data/control.sqlite', 'control')):
            _check_database(Path(scratch) / Path(name).name, name, manifest['schema'][key])
    return manifest


def _check_database(path: Path, name: str, expected_version: int) -> None:
    try:
        conn = sqlite3.connect(f'file:{path.as_posix()}?mode=ro', uri=True)
    except sqlite3.Error as exc:
        raise OpsError(f'Baza {name} w kopii nie otwiera się — kopia odrzucona.') from exc
    try:
        if conn.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
            raise OpsError(f'Kontrola integralności nieudana: {name} — kopia odrzucona mimo zgodnych sum kontrolnych.')
        if conn.execute('PRAGMA foreign_key_check').fetchone() is not None:
            raise OpsError(f'Naruszone powiązania danych (klucze obce) w {name} — kopia odrzucona.')
        if conn.execute('PRAGMA user_version').fetchone()[0] != expected_version:
            raise OpsError(f'Wersja schematu {name} niezgodna z manifestem — kopia odrzucona.')
    except sqlite3.DatabaseError as exc:
        raise OpsError(f'Baza {name} w kopii jest uszkodzona — kopia odrzucona.') from exc
    finally:
        conn.close()


def restore(lay: Layout, archive_path: Path, hook=None, pre_reason: str = 'PRE_RESTORE') -> dict:
    """Restore while the application is stopped. Verified staging, PRE_RESTORE backup, journaled swap — the whole
    operation under the home lock (PF-007): no start-up, migration or second restore can touch the home meanwhile."""
    if running(lay) and not holds_home(lay):
        raise OpsError('Zatrzymaj aplikację przed odtworzeniem kopii (app.lock).')
    with home_lock(lay):
        if running(lay):
            raise OpsError('Zatrzymaj aplikację przed odtworzeniem kopii (app.lock).')
        return _restore(lay, archive_path, hook, pre_reason)


def _restore(lay: Layout, archive_path: Path, hook=None, pre_reason: str = 'PRE_RESTORE') -> dict:
    recover_restore(lay)
    manifest = verify_backup(archive_path)
    now = clock()
    stamp, n = _stamp(now), 1
    while (lay.home / f'pre-restore-{stamp}').exists():  # Sprint 12: a second restore in the same second never reuses the directory
        n += 1
        stamp = f'{_stamp(now)}-{n}'
    staging = lay.home / f'restore-staging-{stamp}'
    shutil.rmtree(staging, ignore_errors=True)
    with zipfile.ZipFile(archive_path) as archive:
        manifest, infos = _checked_members(archive)  # the same contract again on the file actually unpacked
        needed = sum(infos[n].file_size for n in manifest['files'])
        free = shutil.disk_usage(lay.home).free
        if free < 2 * needed + (64 << 20):  # staging + the PRE_RESTORE backup, with a margin
            raise OpsError('Za mało miejsca na dysku do odtworzenia tej kopii — dane bez zmian.')
        for name, digest in manifest['files'].items():  # streamed copy, hashed on the way (PF-012)
            target = staging / name
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open('wb') as sink:
                if _stream(archive, infos[name], sink) != digest:
                    raise OpsError(f'Rozpakowany plik niezgodny z manifestem: {name}.')
    for db in ('data/data.sqlite', 'data/control.sqlite'):
        conn = sqlite3.connect(staging / db)
        try:
            if conn.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
                raise OpsError(f'Kontrola integralności nieudana: {db}.')
        finally:
            conn.close()
    (staging / 'projects').mkdir(exist_ok=True)
    pre = backup(lay, pre_reason) if lay.data_db.exists() and lay.auth_db.exists() else None
    journal = {'state': 'SWAPPING', 'staging': staging.name, 'previous': f'pre-restore-{stamp}', 'done': [], 'archive': archive_path.name,
               'pre_restore_backup': pre.name if pre else None}
    _atomic_write(lay.journal, json.dumps(journal))
    _swap(lay, journal, hook)
    return {**_finish(lay, journal), 'manifest': manifest}


def _swap(lay: Layout, journal: dict, hook=None) -> None:
    staging, previous = lay.home / journal['staging'], lay.home / journal['previous']
    previous.mkdir(exist_ok=True)
    for item in SWAP_ITEMS:
        if item in journal['done']:
            continue
        current, staged = lay.home / item, staging / item
        if staged.exists():
            if current.exists():
                os.replace(current, previous / item)
            if hook:
                hook(item)  # tests interrupt here: old item moved away, new one not yet in place
            os.replace(staged, current)
        journal['done'].append(item)
        _atomic_write(lay.journal, json.dumps(journal))


def _finish(lay: Layout, journal: dict) -> dict:
    conn = sqlite3.connect(lay.auth_db, isolation_level=None)
    try:
        conn.execute('BEGIN IMMEDIATE')
        sessions = conn.execute('DELETE FROM sessions').rowcount
        conn.execute("INSERT INTO audit_log (at, actor_user_id, actor, action, target, new_json, result) VALUES (?, NULL, 'system', "
                     "'BACKUP_RESTORED', ?, ?, 'OK')", (clock().strftime('%Y-%m-%dT%H:%M:%SZ'), journal['archive'],
                                                        json.dumps({'pre_restore_backup': journal['pre_restore_backup']})))
        conn.execute('COMMIT')
    finally:
        conn.close()
    shutil.rmtree(lay.home / journal['staging'], ignore_errors=True)
    lay.journal.unlink()
    LOG.info('backup restored from %s', journal['archive'])
    return {'sessions_invalidated': sessions, 'previous': journal['previous'], 'pre_restore_backup': journal['pre_restore_backup']}


def recover_restore(lay: Layout) -> dict | None:
    """Complete an interrupted restore (roll forward from the verified staging) before anything opens the databases."""
    if not lay.journal.exists():
        return None
    with home_lock(lay):
        return _recover_restore(lay)


def _recover_restore(lay: Layout) -> dict | None:
    if not lay.journal.exists():  # completed by another process before this one got the lock
        return None
    journal = json.loads(lay.journal.read_text(encoding='utf-8'))
    for item in SWAP_ITEMS:
        staged, current = lay.home / journal['staging'] / item, lay.home / item
        if item not in journal['done'] and not staged.exists() and current.exists():
            journal['done'].append(item)  # the move into place happened just before the interruption
    _swap(lay, journal)
    LOG.warning('interrupted restore completed from journal')
    return _finish(lay, journal)


# --- startup, retention, diagnostics --------------------------------------------------------------------------------

def prepare(home: Path, mode: str = 'LOCAL') -> tuple[Layout, dict]:
    """Startup sequence of LOCAL/TEST mode: finish an interrupted restore, create the home, validate the config, back up
    before a schema migration, open (migrate) both databases."""
    lay = Layout(Path(home))
    with home_lock(lay):  # PF-007: restore recovery, home creation and migrations exclusively
        return _prepare(lay, home, mode)


def _prepare(lay: Layout, home: Path, mode: str) -> tuple[Layout, dict]:
    if lay.journal.exists():
        recover_restore(lay)
    lay = init_home(home, mode)
    cfg = load_config(lay)
    setup_logging(lay, cfg)
    expected = expected_versions()
    current = {'data': db_version(lay.data_db), 'control': db_version(lay.auth_db)}
    if current['data'] > expected['data'] or current['control'] > expected['control']:
        raise OpsError('Bazy danych pochodzą z nowszej wersji aplikacji — uruchomienie wstrzymane (zgodność schematu).')
    previous = installed_version(lay)
    from .web.admin import APP_VERSION
    restore_point = previous.get('pre_upgrade') if previous and previous['version'] == APP_VERSION else None
    if previous and previous['version'] != APP_VERSION and (current['data'] or current['control']):
        # Sprint 10: a new program version starts on this data — recoverable state first. Sprint 12: exactly this copy is the
        # restore point of this upgrade, whatever other PRE_UPGRADE copies are made later
        restore_point = backup(lay, 'PRE_UPGRADE').name
    elif 0 < current['data'] < expected['data'] or 0 < current['control'] < expected['control']:
        backup(lay, 'PRE_MIGRATION')
    from . import store
    from .web import auth
    store.connect(lay.data_db).close()
    auth.connect(lay.auth_db).close()
    _atomic_write(lay.home / 'app_version.json', json.dumps({'version': APP_VERSION, 'schema': expected_versions(),
                                                             'previous': previous['version'] if previous else None, 'pre_upgrade': restore_point,
                                                             'at': clock().strftime('%Y-%m-%dT%H:%M:%SZ')}, indent=2))
    return lay, cfg


def installed_version(lay: Layout) -> dict | None:
    """The program version that last opened this data directory (app_version.json), None for a fresh or older home."""
    try:
        return json.loads((Path(lay.home) / 'app_version.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None


def check_upgrade(lay: Layout) -> dict:
    """Sprint 10 / ETAP E: may THIS program open the data directory? Never an older program on a newer schema."""
    from .web.admin import APP_VERSION
    expected = expected_versions()
    current = {'data': db_version(lay.data_db), 'control': db_version(lay.auth_db)}
    newer = current['data'] > expected['data'] or current['control'] > expected['control']
    previous = installed_version(lay)
    return {'program_version': APP_VERSION, 'program_schema': expected, 'home_schema': current,
            'home_version': previous['version'] if previous else None, 'compatible': not newer,
            'migration_needed': not newer and (0 < current['data'] < expected['data'] or 0 < current['control'] < expected['control']),
            'reason': 'Bazy pochodzą z nowszej wersji programu — instalacja starszej wersji na tych danych jest zablokowana.' if newer else ''}


def rollback_upgrade(lay: Layout) -> dict:
    """Restore the newest PRE_UPGRADE backup — run by the PREVIOUS program after its files are back. The backup's schema
    must match this program exactly (restore checks it is not newer; equality is checked here)."""
    candidates = sorted(lay.backups.glob('pf-backup-*-pre_upgrade.zip'), reverse=True)
    if not candidates:
        raise OpsError('Brak kopii PRE_UPGRADE — wycofanie aktualizacji danych nie jest możliwe.')
    manifest = verify_backup(candidates[0])
    expected = expected_versions()
    if manifest['schema'] != {'data': expected['data'], 'control': expected['control']}:
        raise OpsError(f"Kopia PRE_UPGRADE ma schemat {manifest['schema']}, a ten program {expected} — wycofanie wstrzymane (zgodność).")
    result = restore(lay, candidates[0])
    return {'restored': candidates[0].name, 'schema': manifest['schema'], **({'result': result} if isinstance(result, dict) else {})}


# --- manual upgrade confirmation (0.3.0-beta.1, PO decision before the pilot) ---------------------------------------
# After an upgrade the previous program (`<install>.prev`) and the PRE_UPGRADE copy stay until an ADMINISTRATOR decides in
# the Diagnostics Center: confirm (the previous program is removed) or roll back (`Maintenance.exe /rollback`). The first
# successful start no longer confirms anything. State lives in files of the data directory, so it survives a crash or a
# restart and is read by the launcher and the maintenance tool too:
#   upgrade_decision.json          latest decision + history (CONFIRMED / ROLLBACK_REQUESTED), written atomically
#   upgrade_rollback.request       a requested rollback: the launcher exits, Maintenance.exe performs it (also after a restart)
#   upgrade_rollback.result.json   outcome written by Maintenance.exe
#   app_version.json: pre_upgrade  the restore point of this upgrade — the copy made when this version first opened the data
#   upgrade_decision.lock          one decision at a time (an OS file lock, never removed)
DECISION_FILE, ROLLBACK_REQUEST, ROLLBACK_RESULT = 'upgrade_decision.json', 'upgrade_rollback.request', 'upgrade_rollback.result.json'


def install_dir() -> Path | None:
    """The installed program directory (<install>/runtime/python.exe), None when running from the source code."""
    root = Path(sys.executable).resolve().parent.parent
    return root if (root / 'release.json').exists() and (root / 'Maintenance.exe').exists() else None


def previous_program(install: Path) -> Path:
    return install.parent / (install.name + '.prev')


def _read_json(path: Path) -> dict | None:
    try:
        return json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None


RESTORE_POINT_RE = re.compile(r'pf-backup-\d{8}T\d{6}Z(?:-\d{1,3})?-pre_upgrade\.zip')


def _upgrade_identity(lay: Layout, current: str | None) -> str | None:
    """The PRE_UPGRADE copy made when THIS program version first opened the data — it identifies the upgrade."""
    app = installed_version(lay) or {}
    return app.get('pre_upgrade') if app.get('version') == current else None


def _restore_point(lay: Layout, current: str | None) -> Path | None:
    """The copy a rollback of this upgrade restores: the recorded one (never another instead of it); before the first start
    of the new version — the installer's copy, i.e. the newest one, as the data has not been opened since."""
    name = _upgrade_identity(lay, current)
    if name is None:
        return next((p for p in _newest_first(lay) if RESTORE_POINT_RE.fullmatch(p.name)), None) if lay.backups.exists() else None
    path = lay.backups / name if RESTORE_POINT_RE.fullmatch(name) else None
    return path if path and path.exists() else None


_DECISION_GUARD = threading.RLock()


@contextlib.contextmanager
def _decision_lock(lay: Layout):
    """One decision about an upgrade at a time: the threads of the application and the console command."""
    with _DECISION_GUARD, open(Path(lay.home) / 'upgrade_decision.lock', 'a+b') as handle:
        for attempt in range(100):
            try:
                _os_lock(handle)
                break
            except OSError:
                if attempt == 99:
                    raise OpsError('Inna decyzja o aktualizacji jest właśnie zapisywana — spróbuj ponownie za chwilę.') from None
                time.sleep(0.1)
        try:
            yield
        finally:
            _os_unlock(handle)


def _archive_schema(path: Path) -> dict | None:
    """The schema recorded in an archive's manifest (cheap; full verification: verify_backup)."""
    try:
        with zipfile.ZipFile(path) as archive:
            return json.loads(archive.read('manifest.json')).get('schema')
    except (OSError, KeyError, ValueError, zipfile.BadZipFile):
        return None


def upgrade_status(lay: Layout, install: Path | None) -> dict:
    """What the administrator decides about: the installed and the previous program, the data, the PRE_UPGRADE copy."""
    if install is None:
        return {'available': False, 'pending': False}
    current = _read_json(install / 'release.json') or {}
    prev_dir = previous_program(install)
    previous = _read_json(prev_dir / 'release.json')
    app = installed_version(lay) or {}
    decision = _read_json(lay.home / DECISION_FILE)
    request = _read_json(lay.home / ROLLBACK_REQUEST)
    result = _read_json(lay.home / ROLLBACK_RESULT)
    expected = expected_versions()
    schema = {'data': db_version(lay.data_db), 'control': db_version(lay.auth_db)}
    identity = _upgrade_identity(lay, current.get('version'))
    archive = _restore_point(lay, current.get('version'))
    archive_schema = _archive_schema(archive) if archive else None
    previous_schema = (previous or {}).get('schema')
    # a confirmation counts only for the upgrade it was given for (the same version may be installed again later)
    confirmed = bool(decision and decision.get('decision') == 'CONFIRMED' and decision.get('version') == current.get('version')
                     and decision.get('pre_upgrade') == identity)
    pending = previous is not None and not confirmed
    checks = [
        ('Program i dane w tej samej wersji', app.get('version') == current.get('version'),
         f"program {current.get('version') or '?'}, dane otwarte przez {app.get('version') or 'brak zapisu'}"),
        ('Schemat bazy zgodny z programem', schema == {'data': expected['data'], 'control': expected['control']},
         f"dane v{schema['data']}, kontrola v{schema['control']} (program: v{expected['data']} / v{expected['control']})"),
        ('Poprzednia wersja programu zachowana', previous is not None, f"{(previous or {}).get('version') or 'brak'} ({prev_dir.name})"),
        ('Kopia PRE_UPGRADE zgodna z poprzednią wersją', bool(archive_schema and previous_schema and
                                                           {k: archive_schema.get(k) for k in ('data', 'control')} ==
                                                           {k: previous_schema.get(k) for k in ('data', 'control')}),
         f"{archive.name if archive else ('brak kopii tej aktualizacji: ' + identity) if identity else 'brak kopii'} — schemat kopii {archive_schema or '?'}, poprzedniego programu {previous_schema or '?'}"),
    ]
    return {'available': True, 'pending': pending, 'current': current.get('version'), 'previous': (previous or {}).get('version'),
            'opened_by': app.get('version'), 'checks': [{'name': n, 'ok': ok, 'detail': d} for n, ok, d in checks],
            'can_confirm': pending and request is None and checks[0][1] and checks[1][1],
            'can_rollback': pending and request is None and all(ok for _, ok, _ in checks[2:]),
            'request': request, 'result': result, 'decision': decision, 'confirmed': confirmed, 'pre_upgrade': archive.name if archive else None,
            'identity': identity}


def _record_decision(lay: Layout, decision: str, status: dict, username: str, **extra) -> dict:
    old = _read_json(lay.home / DECISION_FILE) or {}
    entry = {'decision': decision, 'version': status['current'], 'previous': status['previous'], 'pre_upgrade': status['identity'], 'by': username,
             'at': clock().strftime('%Y-%m-%dT%H:%M:%SZ'), **extra}
    _atomic_write(lay.home / DECISION_FILE, json.dumps({**entry, 'history': (old.get('history') or [])[-19:] + [entry]}, indent=2,
                                                       ensure_ascii=False))
    return entry


def confirm_upgrade(lay: Layout, install: Path | None, username: str) -> dict:
    """Conscious confirmation: the previous program is removed (rollback no longer possible); recovery points stay."""
    with _decision_lock(lay):
        return _confirm_upgrade(lay, install, username)


def _confirm_upgrade(lay: Layout, install: Path | None, username: str) -> dict:
    st = upgrade_status(lay, install)
    if not st['available'] or not st['pending']:
        raise OpsError('Brak aktualizacji oczekującej na zatwierdzenie.')
    if not st['can_confirm']:
        failed = [c['name'] for c in st['checks'][:2] if not c['ok']]
        raise OpsError('Nie można zatwierdzić aktualizacji: ' + (', '.join(failed) if failed else 'trwa wycofywanie') + '.')
    entry = _record_decision(lay, 'CONFIRMED', st, username)
    try:
        shutil.rmtree(previous_program(install))
    except OSError as exc:  # e.g. a file still open: Maintenance.exe /cleanup (run by the launcher) removes it later
        LOG.warning('previous program left for the launcher cleanup: %s', exc)
    LOG.info('upgrade %s confirmed', st['current'])  # who decided: the audit and upgrade_decision.json — logins never go to the log
    return entry


def _detached(args: list[str]) -> None:
    flags = 0x00000008 | 0x00000200 if os.name == 'nt' else 0  # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
    import subprocess
    subprocess.Popen(args, creationflags=flags, close_fds=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


START_WAIT = 3.0  # seconds the administrator's answer waits for the tool to start; a later failure is reported in the panel


def _start_rollback_tool(lay: Layout, args: list[str], request: dict, spawn, failure: list[str]) -> None:
    """Runs in its own thread: Windows may hold the first start of a freshly installed program for tens of seconds (26 s
    measured). A failure cancels the request, so nothing is pending, and is shown in the Diagnostics Center."""
    try:
        spawn(args)
    except OSError as exc:
        failure.append(f'Nie udało się uruchomić narzędzia wycofania ({exc}) — nic nie zmieniono.')
        LOG.error('rollback tool not started: %s', exc)
        try:
            _atomic_write(lay.home / ROLLBACK_RESULT, json.dumps({'result': 'FAILED', 'from': request['from'], 'to': None, 'detail': failure[0],
                                                                  'at': clock().strftime('%Y-%m-%dT%H:%M:%SZ')}, ensure_ascii=False))
        finally:
            (lay.home / ROLLBACK_REQUEST).unlink(missing_ok=True)


def request_rollback(lay: Layout, install: Path | None, username: str, spawn=None) -> dict:
    """Checks everything that can be checked while the application runs (versions, schemas, the PRE_UPGRADE copy fully
    verified), records the request and starts Maintenance.exe, which waits for the launcher to close, stops the
    application, backs up the CURRENT data (PRE_ROLLBACK), restores PRE_UPGRADE and puts the previous program back."""
    with _decision_lock(lay):
        return _request_rollback(lay, install, username, spawn)


def _request_rollback(lay: Layout, install: Path | None, username: str, spawn=None) -> dict:
    st = upgrade_status(lay, install)
    if not st['available'] or not st['pending']:
        raise OpsError('Brak aktualizacji, którą można wycofać.')
    if st['request']:
        raise OpsError('Wycofanie zostało już zlecone — trwa albo czeka na zamknięcie launchera.')
    if not st['can_rollback']:
        raise OpsError('Nie można wycofać aktualizacji: ' + ', '.join(c['name'] for c in st['checks'][2:] if not c['ok']) + '.')
    archive = lay.backups / st['pre_upgrade']
    verify_backup(archive)  # the whole archive, not only its manifest
    log = lay.logs / f"rollback-{clock().strftime('%Y%m%dT%H%M%SZ')}.log"
    request = {'from': st['current'], 'to': st['previous'], 'by': username, 'at': clock().strftime('%Y-%m-%dT%H:%M:%SZ'),
               'pre_upgrade': archive.name, 'pre_upgrade_sha256': _sha256(archive), 'log': str(log)}
    _atomic_write(lay.home / ROLLBACK_REQUEST, json.dumps(request, indent=2, ensure_ascii=False))
    (lay.home / ROLLBACK_RESULT).unlink(missing_ok=True)
    args = [str(install / 'Maintenance.exe'), '/rollback', '/S', '/WAITLAUNCHER', f'/DATA={lay.home}', f'/LOG={log}']
    failure: list[str] = []
    starter = threading.Thread(target=_start_rollback_tool, args=(lay, args, request, spawn or _detached, failure), name='rollback-start')
    starter.start()  # not a daemon: stopping the server does not abandon a start in progress
    starter.join(START_WAIT)
    if failure:
        raise OpsError(failure[0])
    _record_decision(lay, 'ROLLBACK_REQUESTED', st, username, log=str(log))
    LOG.info('rollback of %s to %s requested', st['current'], st['previous'])
    return request


def rollback_prepare(lay: Layout, previous_dir: Path, expected_archive: str = '') -> dict:
    """Run by Maintenance.exe with the CURRENT program before the directories are swapped: the PRE_UPGRADE copy of this
    upgrade (the requested one, with the checksum recorded at the request) must have exactly the previous program's
    schema; the current data is backed up as PRE_ROLLBACK and the copy is restored (journaled). The previous program
    never has to open data of a newer schema. Repeating it after an interruption restores the same copy again."""
    from .web.admin import APP_VERSION
    previous = _read_json(Path(previous_dir) / 'release.json')
    if not previous or not previous.get('schema'):
        raise OpsError('Brak poprzedniej wersji programu (release.json) — wycofanie przerwane, nic nie zmieniono.')
    request = _read_json(lay.home / ROLLBACK_REQUEST)
    if request and request.get('pre_upgrade'):
        name = str(request['pre_upgrade'])
        archive = lay.backups / name if RESTORE_POINT_RE.fullmatch(name) else None
        if archive is None or not archive.exists():
            raise OpsError('Brak kopii PRE_UPGRADE wskazanej w zleceniu — wycofanie przerwane, nic nie zmieniono.')
        if request.get('pre_upgrade_sha256') and _sha256(archive) != request['pre_upgrade_sha256']:
            raise OpsError('Kopia PRE_UPGRADE zmieniła się od zlecenia wycofania — wycofanie przerwane, nic nie zmieniono.')
    else:  # no request, or one naming no copy (0.3.0-beta.1 format, recorded by hand): as Setup.cs, the copy of this upgrade
        archive = _restore_point(lay, APP_VERSION)
    if archive is None:
        raise OpsError('Brak kopii PRE_UPGRADE — wycofanie przerwane, nic nie zmieniono.')
    if expected_archive and archive.name != expected_archive:
        raise OpsError('Narzędzie wycofania sprawdziło inną kopię PRE_UPGRADE niż przypisana do tej aktualizacji — wycofanie przerwane, nic nie zmieniono.')
    manifest = verify_backup(archive)
    want = {k: previous['schema'][k] for k in ('data', 'control')}
    if {k: manifest['schema'][k] for k in ('data', 'control')} != want:
        raise OpsError(f"Kopia PRE_UPGRADE ma schemat {manifest['schema']}, a poprzedni program {want} — wycofanie przerwane, nic nie zmieniono.")
    result = restore(lay, archive, pre_reason='PRE_ROLLBACK')
    # the data belongs to the previous version again: its next upgrade makes and records its own copy
    _atomic_write(lay.home / 'app_version.json', json.dumps({'version': previous.get('version'), 'schema': want, 'previous': None,
                                                             'at': clock().strftime('%Y-%m-%dT%H:%M:%SZ')}, indent=2))
    return {'restored': archive.name, 'schema': manifest['schema'], 'pre_rollback_backup': result.get('pre_restore_backup'),
            'previous_version': previous.get('version')}


def setup_needed(conn_ctl) -> bool:
    return conn_ctl.execute("SELECT 1 FROM users WHERE system_role = 'ADMIN' AND active = 1").fetchone() is None


USERNAME = re.compile(r'[a-z0-9][a-z0-9._-]{2,39}')


def create_first_admin(conn_ctl, org_name: str, username: str, display_name: str, password: str, confirm: str | None = None) -> int:
    """First-run wizard: check-and-create in ONE write transaction, so two concurrent attempts cannot both succeed."""
    from .web import auth
    username, display_name, org_name = username.strip().lower(), display_name.strip(), org_name.strip()
    if not USERNAME.fullmatch(username):
        raise OpsError('Login: 3–40 znaków — małe litery, cyfry, kropka, podkreślenie, myślnik.')
    if len(password) < 12 or (confirm is not None and password != confirm):
        raise OpsError('Hasło administratora: co najmniej 12 znaków, oba pola identyczne.')
    if not 2 <= len(org_name) <= 120:
        raise OpsError('Nazwa organizacji: 2–120 znaków.')
    digest = auth.hash_password(password)
    stamp = clock().strftime('%Y-%m-%dT%H:%M:%SZ')
    conn_ctl.execute('BEGIN IMMEDIATE')
    try:
        if not setup_needed(conn_ctl):
            raise OpsError('Administrator już istnieje — kreator pierwszego uruchomienia jest zamknięty.')
        user_id = conn_ctl.execute("INSERT INTO users (username, display_name, password_hash, system_role, credential_issuer) "
                                   "VALUES (?, ?, ?, 'ADMIN', 'setup')",
                                   (username, display_name or username, digest)).lastrowid
        conn_ctl.execute('UPDATE users SET must_change_password = 0 WHERE id = ?', (user_id,))  # chosen by the person right now
        conn_ctl.execute('INSERT INTO organization (id, name) VALUES (1, ?) ON CONFLICT (id) DO UPDATE SET name = excluded.name', (org_name,))
        conn_ctl.execute("INSERT INTO audit_log (at, actor_user_id, actor, action, target, new_json, result) VALUES (?, ?, ?, 'FIRST_ADMIN_CREATED', ?, ?, 'OK')",
                         (stamp, user_id, username, username, json.dumps({'organization': org_name}, ensure_ascii=False)))
        conn_ctl.execute('COMMIT')
    except BaseException:
        conn_ctl.execute('ROLLBACK')
        raise
    LOG.info('first administrator created')
    return user_id


def apply_retention(lay: Layout, days: int | None = None) -> dict:
    """Operational logs only (AI call log, settled reservations, job runs and their generated reports). Business
    history (snapshots, events, decisions) and the audit log are never deleted here."""
    days = days or _config_or_default(lay)['retention_days_logs']
    cutoff = (clock() - timedelta(days=days)).strftime('%Y-%m-%dT%H:%M:%SZ')
    conn = sqlite3.connect(lay.auth_db, isolation_level=None)
    try:
        conn.execute('PRAGMA foreign_keys = ON')
        conn.execute('BEGIN IMMEDIATE')
        out = {'ai_calls': conn.execute('DELETE FROM ai_calls WHERE at < ?', (cutoff,)).rowcount,
               'ai_reservations': conn.execute("DELETE FROM ai_reservations WHERE state != 'RESERVED' AND created_at < ?", (cutoff,)).rowcount,
               'generated_reports': conn.execute('DELETE FROM generated_reports WHERE generated_at < ?', (cutoff,)).rowcount}
        out['job_runs'] = conn.execute("DELETE FROM job_runs WHERE finished_at IS NOT NULL AND finished_at < ? AND id NOT IN "
                                       '(SELECT job_run_id FROM generated_reports WHERE job_run_id IS NOT NULL)', (cutoff,)).rowcount
        conn.execute('COMMIT')
    finally:
        conn.close()
    LOG.info('retention applied (%s days): %s', days, out)
    return out


def _config_or_default(lay: Layout) -> dict:
    try:
        return load_config(lay)
    except OpsError:
        return dict(DEFAULTS)


def auto_backup_due(lay: Layout, cfg: dict) -> bool:
    if not cfg['auto_backup_hours']:
        return False
    latest = sorted(lay.backups.glob('pf-backup-*.zip'), key=lambda p: p.stat().st_mtime, reverse=True)
    return not latest or datetime.fromtimestamp(latest[0].stat().st_mtime, timezone.utc) < clock() - timedelta(hours=cfg['auto_backup_hours'])


def diagnostics(lay: Layout) -> dict:
    """Checks for the operations page and the CLI: config, schema, integrity, disk, backups, journal, logs."""
    checks = []

    def add(name, ok, detail, level='ERROR'):
        checks.append({'name': name, 'status': 'OK' if ok else level, 'detail': detail})
    try:
        cfg = load_config(lay)
        add('Konfiguracja', True, f"tryb {cfg['mode']}, {cfg['host']}:{cfg['port']}, harmonogram w tle: {'tak' if cfg['scheduler_thread'] else 'nie'}")
    except OpsError as exc:
        cfg = dict(DEFAULTS)
        add('Konfiguracja', False, str(exc))
    expected = expected_versions()
    for key, path in (('data', lay.data_db), ('control', lay.auth_db)):
        version = db_version(path)
        add(f'Schemat bazy {key}', version == expected[key], f'v{version} (oczekiwana v{expected[key]})')
        if path.exists():
            conn = sqlite3.connect(f'file:{path.as_posix()}?mode=ro', uri=True)
            try:
                result = conn.execute('PRAGMA quick_check').fetchone()[0]
            finally:
                conn.close()
            add(f'Integralność bazy {key}', result == 'ok', result)
    free = shutil.disk_usage(lay.home).free
    add('Wolne miejsce', free > 1_000_000_000, f'{free // 1_000_000} MB', 'WARN')
    latest = backups(lay)
    age_ok = bool(latest) and not auto_backup_due(lay, {**cfg, 'auto_backup_hours': max(cfg.get('auto_backup_hours') or 48, 48)})
    add('Kopie zapasowe', age_ok, f'{len(latest)} kopii, najnowsza: {latest[0]["name"] if latest else "brak"}', 'WARN')
    add('Odtwarzanie przerwane', not lay.journal.exists(), 'dziennik odtwarzania obecny — dokończ: python -m project_flow.ops restore --recover'
        if lay.journal.exists() else 'brak')
    log = lay.logs / 'projectflow.log'
    add('Dziennik aplikacji', True, f'{log} ({log.stat().st_size // 1024} KB)' if log.exists() else 'jeszcze nie utworzono')
    return {'home': str(lay.home), 'checks': checks, 'ok': all(c['status'] == 'OK' for c in checks if c['status'] != 'WARN')}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description='ProjectFlow AI — operacje trybu LOCAL (kopie, odtwarzanie, diagnostyka, retencja)')
    p.add_argument('command', choices=('init', 'diagnose', 'backup', 'verify', 'restore', 'retention', 'emergency-access', 'check-upgrade',
                                       'rollback-upgrade', 'rollback-prepare', 'upgrade-status', 'confirm-upgrade'))
    p.add_argument('--previous-program', type=Path, default=None, help='rollback-prepare: the previous program directory (<install>.prev)')
    p.add_argument('archive', nargs='?', type=Path)
    p.add_argument('--home', type=Path, default=None)
    p.add_argument('--mode', default='LOCAL', choices=('LOCAL', 'TEST'))
    p.add_argument('--recover', action='store_true', help='restore: only complete an interrupted restore')
    p.add_argument('--username', default='', help='emergency-access: account')
    p.add_argument('--project', default='', help='emergency-access: project')
    p.add_argument('--role', default='PROJECT_MANAGER', help='emergency-access: project role')
    p.add_argument('--reason', default='', help='emergency-access: written reason (audited)')
    p.add_argument('--hours', type=int, default=8, help='emergency-access: validity in hours (1-24 under the pilot policy, then the grant expires)')
    args = p.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):  # Sprint 11 (CI Windows, cp1252): never fail an operation on printing Polish text
        if hasattr(stream, 'reconfigure'):
            stream.reconfigure(errors='replace')
    lay = Layout(args.home or default_home())
    try:
        if args.command == 'init':
            lay, _ = prepare(lay.home, args.mode)
            print(f'Katalog gotowy: {lay.home}')
        elif args.command == 'diagnose':
            print(json.dumps(diagnostics(lay), indent=2, ensure_ascii=False))
        elif args.command == 'backup':
            reason = args.reason.upper() if args.reason.upper() in ('MANUAL', 'PRE_UPGRADE', 'PRE_ROLLBACK') else 'MANUAL'
            print(f'Utworzono kopię: {backup(lay, reason)}')
        elif args.command == 'check-upgrade':  # Sprint 10: the installer asks the NEW program before swapping files
            result = check_upgrade(lay)
            print(json.dumps(result, ensure_ascii=False))
            return 0 if result['compatible'] else 3
        elif args.command == 'rollback-prepare':  # 0.3.0: run by the CURRENT program before the swap (Maintenance.exe /rollback)
            if args.previous_program is None:
                raise OpsError('Podaj --previous-program.')
            print(json.dumps(rollback_prepare(lay, args.previous_program, args.archive.name if args.archive else ''), ensure_ascii=False, default=str))
        elif args.command == 'upgrade-status':
            print(json.dumps(upgrade_status(lay, install_dir()), indent=2, ensure_ascii=False, default=str))
        elif args.command == 'confirm-upgrade':  # IT at the OS console: an ACTIVE administrator account is named and audited
            from . import control
            from .web import auth
            conn = auth.connect(lay.auth_db)
            try:
                row = conn.execute("SELECT id, username, display_name, system_role FROM users WHERE username = ? AND active = 1 AND system_role = 'ADMIN'",
                                   (args.username,)).fetchone()
                if row is None:
                    raise OpsError('Podaj --username aktywnego administratora.')
                entry = confirm_upgrade(lay, install_dir(), row[1])
                control.audit(conn, {'id': row[0], 'username': row[1], 'display_name': row[2], 'system_role': row[3]}, 'UPGRADE_CONFIRMED',
                              target=entry['version'], new={'previous': entry['previous'], 'via': 'konsola (ops confirm-upgrade)'})
                conn.commit()
            finally:
                conn.close()
            print(json.dumps(entry, ensure_ascii=False))
        elif args.command == 'rollback-upgrade':  # Sprint 10: run by the previous program after its files are back
            print(json.dumps(rollback_upgrade(lay), ensure_ascii=False, default=str))
        elif args.command == 'verify':
            print(json.dumps(verify_backup(args.archive), indent=2, ensure_ascii=False))
        elif args.command == 'restore':
            result = recover_restore(lay) if args.recover else restore(lay, args.archive)
            print(json.dumps(result, indent=2, ensure_ascii=False, default=str))
        elif args.command == 'retention':
            print(json.dumps(apply_retention(lay), ensure_ascii=False))
        elif args.command == 'emergency-access':  # A01: break-glass at the OS console, outside the app's administrators
            from . import control
            from .web import auth
            conn = auth.connect(lay.auth_db)
            try:
                expires = control.emergency_access(conn, args.username, args.project, args.role, args.reason, hours=args.hours)
            except control.ControlError as exc:
                raise OpsError(str(exc)) from exc
            finally:
                conn.close()
            print(f'Dostęp awaryjny: {args.username} → {args.project} ({args.role}) do {expires} (UTC); zapisano w audycie '
                  'EMERGENCY_ACCESS_GRANTED, wygaśnie automatycznie (EMERGENCY_ACCESS_EXPIRED).')
    except OpsError as exc:
        print(f'Błąd: {exc}', file=sys.stderr)
        return 2
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
