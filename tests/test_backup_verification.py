"""PF-012 (CT-06): backup verification and restore are bounded and validate the archive contract before any change.

Small archives with LOW test limits (members, manifest, member and total size), duplicate names, missing / extra /
required entries and an invalid manifest schema are rejected before unpacking — the home stays untouched (no staging,
no journal, same data). A large valid backup is verified and restored with bounded memory (streamed members).
"""
import hashlib
import json
import shutil
import sqlite3
import tracemalloc
import warnings
import zipfile
from collections import namedtuple

import pytest

from project_flow import ops
from test_operations import ctl, home, seed, users  # noqa: F401


def craft(path, members: dict[str, bytes], manifest: dict | None = None, extra: list[tuple[str, bytes]] = ()):
    """An archive with a manifest computed from `members` (or the given one) and optional raw extra entries."""
    if manifest is None:
        manifest = {'format': ops.FORMAT, 'app_version': 't', 'created_at': 't', 'reason': 'TEST', 'schema': {'data': 1, 'control': 1},
                    'files': {n: hashlib.sha256(b).hexdigest() for n, b in members.items()}, 'excluded': []}
    with warnings.catch_warnings():
        warnings.simplefilter('ignore')  # zipfile warns about duplicate names — that is the point of one case
        with zipfile.ZipFile(path, 'w') as z:
            for n, b in members.items():
                z.writestr(n, b)
            for n, b in extra:
                z.writestr(n, b)
            z.writestr('manifest.json', json.dumps(manifest))
    return path


VALID = {'data/data.sqlite': b'd' * 100, 'data/control.sqlite': b'c' * 100, 'projects/P1/a.xlsx': b'x' * 100}


def untouched(lay, before: dict):
    assert not lay.journal.exists() and not list(lay.home.glob('restore-staging-*'))
    assert users(lay) == before['users'] and (lay.projects / 'P1' / 'harmonogram.xlsx').read_bytes() == before['workbook']


@pytest.mark.parametrize('limits, members, extra, message', [
    ({'MAX_MEMBERS': 3}, VALID, [], 'więcej niż 3 elementów'),
    ({'MAX_MEMBER_BYTES': 50}, VALID, [], 'dopuszczalny rozmiar po rozpakowaniu'),
    ({'MAX_TOTAL_BYTES': 250}, VALID, [], 'dopuszczalny rozmiar po rozpakowaniu'),
    ({'MAX_MANIFEST_BYTES': 20}, VALID, [], 'Manifest kopii przekracza'),
    ({}, VALID, [('projects/P1/a.xlsx', b'y' * 100)], 'zduplikowane'),
    ({}, VALID, [('projects/P1/extra.xlsx', b'z')], 'manifest niezgodny'),
    ({}, {k: v for k, v in VALID.items() if k != 'data/control.sqlite'}, [], 'manifest niezgodny'),
], ids=['too-many-members', 'member-too-big', 'total-too-big', 'manifest-too-big', 'duplicate-name', 'entry-not-in-manifest',
        'required-database-missing'])
def test_archives_outside_the_budget_or_contract_are_rejected_before_any_change(home, tmp_path, monkeypatch, limits, members, extra, message):
    seed(home)
    before = {'users': users(home), 'workbook': (home.projects / 'P1' / 'harmonogram.xlsx').read_bytes()}
    archive = craft(tmp_path / 'bad.zip', members, extra=extra)
    for name, value in limits.items():
        monkeypatch.setattr(ops, name, value)
    with pytest.raises(ops.OpsError, match=message):
        ops.verify_backup(archive)
    with pytest.raises(ops.OpsError, match=message):
        ops.restore(home, archive)
    untouched(home, before)


def real_db(tmp_path, name, version) -> bytes:
    """A05: a valid backup carries real databases (verification also checks their content), here tiny ones."""
    path = tmp_path / name
    conn = sqlite3.connect(path)
    conn.execute('CREATE TABLE t (x INTEGER)')
    conn.execute(f'PRAGMA user_version = {version}')
    conn.commit()
    conn.close()
    return path.read_bytes()


@pytest.mark.parametrize('broken', [
    lambda m: {**m, 'files': {**m['files'], 'data/data.sqlite': 'not-a-sha256'}},
    lambda m: {**m, 'schema': {'data': 1}},
    lambda m: {**m, 'schema': {'data': '1', 'control': 1}},
    lambda m: {**m, 'files': {k: v for k, v in m['files'].items() if k != 'projects/P1/a.xlsx'}},
    lambda m: [m],
], ids=['digest-not-hex', 'schema-key-missing', 'schema-not-int', 'entry-missing-in-manifest', 'manifest-not-object'])
def test_manifest_schema_is_validated(tmp_path, broken):
    members = {**VALID, 'data/data.sqlite': real_db(tmp_path, 'd.sqlite', 1), 'data/control.sqlite': real_db(tmp_path, 'c.sqlite', 1)}
    good = {'format': ops.FORMAT, 'app_version': 't', 'created_at': 't', 'reason': 'TEST', 'schema': {'data': 1, 'control': 1},
            'files': {n: hashlib.sha256(b).hexdigest() for n, b in members.items()}, 'excluded': []}
    ops.verify_backup(craft(tmp_path / 'good.zip', members, good))
    with pytest.raises(ops.OpsError, match='manifest niezgodny'):
        ops.verify_backup(craft(tmp_path / 'broken.zip', members, broken(good)))


def test_restore_checks_free_disk_space_before_unpacking(home, monkeypatch):
    seed(home)
    archive = ops.backup(home, 'MANUAL')
    before = {'users': users(home), 'workbook': (home.projects / 'P1' / 'harmonogram.xlsx').read_bytes()}
    usage = namedtuple('usage', 'total used free')
    monkeypatch.setattr(shutil, 'disk_usage', lambda _path: usage(10 << 30, 10 << 30, 1024))
    with pytest.raises(ops.OpsError, match='Za mało miejsca'):
        ops.restore(home, archive)
    untouched(home, before)


def test_large_valid_backup_is_verified_and_restored_with_bounded_memory(home):
    seed(home)
    size = 48 << 20  # one 48 MiB project file
    with (home.projects / 'P1' / 'duzy-plik.bin').open('wb') as out:
        for _ in range(size >> 20):
            out.write(b'\0' * (1 << 20))
    archive = ops.backup(home, 'MANUAL')
    tracemalloc.start()
    try:
        ops.verify_backup(archive)
        verify_peak = tracemalloc.get_traced_memory()[1]
        tracemalloc.reset_peak()
        ops.restore(home, archive)
        restore_peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    assert verify_peak < 16 << 20 and restore_peak < 16 << 20, (verify_peak, restore_peak)  # far below the 48 MiB member
    assert (home.projects / 'P1' / 'duzy-plik.bin').stat().st_size == size
