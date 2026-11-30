"""PF-005 (CT-04): a backup is published only as a verified, internally consistent archive.

Every live file (config.json, projects/**) is read once into a work directory and hashed while it is copied; the
archive is packed from these copies, verified as a .part and only then renamed to .zip. A file changing during the read
is retried and then refused with a clear error; a failed write or verification leaves no .part and keeps earlier
backups; concurrent backups get distinct names; retention runs only after a verified publish.
"""
import hashlib
import os
import threading
import time
import zipfile
from pathlib import Path

import pytest

from project_flow import ops
from test_operations import home, seed  # noqa: F401

WORKBOOK = 'projects/P1/harmonogram.xlsx'


def published(lay):
    return sorted(lay.backups.glob('pf-backup-*.zip'))


def partials(lay):
    return sorted(lay.backups.glob('*.part')) + sorted(lay.backups.glob('.work-*'))


def test_file_changed_right_after_it_was_hashed_never_yields_an_unverifiable_archive(home, monkeypatch):
    """The audit's reproduction: the live file changes between computing its hash and packing it."""
    seed(home)
    live = home.projects / 'P1' / 'harmonogram.xlsx'
    original_hash = ops._sha256
    original_copy = getattr(ops, '_stable_copy', None)

    def hash_then_change(path):
        digest = original_hash(path)
        if Path(path) == live:
            live.write_bytes(b'PK-changed-after-hashing')
        return digest

    def copy_then_change(src, dst, name):
        digest = original_copy(src, dst, name)
        if name == WORKBOOK:
            live.write_bytes(b'PK-changed-after-copying')
        return digest

    monkeypatch.setattr(ops, '_sha256', hash_then_change)
    if original_copy is not None:
        monkeypatch.setattr(ops, '_stable_copy', copy_then_change)
    archive = ops.backup(home, 'MANUAL')
    manifest = ops.verify_backup(archive)  # published => verifiable
    with zipfile.ZipFile(archive) as z:
        stored = z.read(WORKBOOK)
    assert hashlib.sha256(stored).hexdigest() == manifest['files'][WORKBOOK] and stored == b'PK-synthetic-workbook'
    assert not partials(home)


def test_file_written_during_the_read_is_refused_and_earlier_backups_survive(home, monkeypatch):
    seed(home)
    earlier = ops.backup(home, 'MANUAL')
    live = home.projects / 'P1' / 'harmonogram.xlsx'
    real_stat, calls = Path.stat, {'n': 0}

    def unstable_stat(self, *args, **kwargs):
        st = real_stat(self, *args, **kwargs)
        if self == live:  # every read sees a different modification time: the writer never finishes
            calls['n'] += 1
            return os.stat_result(tuple(st[:10]), {'st_mtime_ns': st.st_mtime_ns + calls['n'], 'st_mtime': st.st_mtime})
        return st

    monkeypatch.setattr(Path, 'stat', unstable_stat)
    with pytest.raises(ops.OpsError, match='zmieniał się podczas tworzenia kopii'):
        ops.backup(home, 'MANUAL')
    monkeypatch.setattr(Path, 'stat', real_stat)
    assert published(home) == [earlier] and not partials(home)
    ops.verify_backup(earlier)
    assert calls['n'] >= 2 * ops.STABLE_READ_ATTEMPTS  # retried before refusing


def test_write_failure_and_failed_verification_leave_no_partial_archive(home, monkeypatch):
    seed(home)
    earlier = ops.backup(home, 'MANUAL')
    real_writestr = zipfile.ZipFile.writestr

    def disk_full(self, name, *args, **kwargs):
        if name == 'manifest.json':
            raise OSError(28, 'No space left on device')
        return real_writestr(self, name, *args, **kwargs)

    monkeypatch.setattr(zipfile.ZipFile, 'writestr', disk_full)
    with pytest.raises(OSError):
        ops.backup(home, 'MANUAL', keep=1)
    monkeypatch.setattr(zipfile.ZipFile, 'writestr', real_writestr)
    assert published(home) == [earlier] and not partials(home)  # nothing published, retention did not run
    real_verify = ops.verify_backup

    def reject_part(path):
        if str(path).endswith('.part'):
            raise ops.OpsError('Suma kontrolna niezgodna: symulacja')
        return real_verify(path)

    monkeypatch.setattr(ops, 'verify_backup', reject_part)
    with pytest.raises(ops.OpsError, match='nie przeszła weryfikacji'):
        ops.backup(home, 'MANUAL', keep=1)
    assert published(home) == [earlier] and not partials(home)
    real_verify(earlier)


def test_concurrent_backups_publish_distinct_verified_archives(home, monkeypatch):
    seed(home)
    fixed = ops.clock()
    monkeypatch.setattr(ops, 'clock', lambda: fixed)  # same second for both
    results, errors = [], []

    def run():
        try:
            results.append(ops.backup(home, 'MANUAL', keep=10))
        except Exception as exc:  # noqa: BLE001 - collected for the assertion
            errors.append(exc)

    threads = [threading.Thread(target=run) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(30)
    assert not errors and len(set(results)) == 2
    for archive in results:
        ops.verify_backup(archive)


def test_retention_keeps_the_newest_verified_copy_and_stale_partials_are_cleaned(home):
    seed(home)
    home.backups.mkdir(exist_ok=True)
    stale, fresh = home.backups / 'pf-backup-old.zip.part', home.backups / 'pf-backup-running.zip.part'
    for p in (stale, fresh):
        p.write_bytes(b'partial')
    old = time.time() - 2 * ops.STALE_PARTIAL_SECONDS
    os.utime(stale, (old, old))
    first = ops.backup(home, 'MANUAL', keep=1)
    second = ops.backup(home, 'MANUAL', keep=0)  # keep is never below one: the verified copy just made stays
    assert published(home) == [second] and not first.exists()
    ops.verify_backup(second)
    assert not stale.exists() and fresh.exists()  # an attempt that may still run is left alone
