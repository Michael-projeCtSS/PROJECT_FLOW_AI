"""PF-007 (CT-06): one inter-process lock per LOCAL home serialises start-up, migrations and restore.

Real second processes (subprocess) with barriers on the protected operations: while one process restores (stopped in
the middle of the journaled swap) or runs the application, another process can neither prepare (start / migrate /
recover) nor restore the same home. A process killed in the middle of a restore releases the lock (OS) and the next
process takes it over and completes the journal.
"""
import os
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

from project_flow import ops
from test_operations import ctl, home, seed, users  # noqa: F401
from project_flow.web import auth
from test_web import PASSWORD

REPO = Path(__file__).resolve().parents[1]
WORKER = textwrap.dedent('''
    import os, sys
    from pathlib import Path
    from project_flow import ops
    lay = ops.Layout(Path(sys.argv[1]))
    if sys.argv[2] == 'hold':            # the running LOCAL application keeps the home for its lifetime
        ops.acquire_home(lay)
        print('LOCKED', flush=True)
        sys.stdin.readline()
    else:                                # a restore that stops after the first swapped item
        first = []
        def hook(item):
            if first:
                return
            first.append(item)
            print('SWAPPING', item, flush=True)
            if sys.stdin.readline().strip() == 'die':
                os._exit(9)              # power loss: no cleanup, the OS releases the lock
        ops.restore(lay, Path(sys.argv[3]), hook=hook)
        print('RESTORED', flush=True)
''')


def worker(*args):
    env = {**os.environ, 'PYTHONPATH': str(REPO)}
    return subprocess.Popen([sys.executable, '-c', WORKER, *map(str, args)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, text=True, encoding='utf-8', cwd=REPO, env=env)


def wait_for(proc, word):
    line = proc.stdout.readline()
    assert line.startswith(word), (line, proc.stderr.read() if proc.poll() is not None else '')


@pytest.fixture
def archive(home):
    seed(home)
    made = ops.backup(home, 'MANUAL')
    conn = ctl(home)
    auth.create_user(conn, 'after', 'Po kopii', PASSWORD, 'USER', {})
    conn.close()
    return made


def test_no_start_up_or_second_restore_while_another_process_restores(home, archive):
    restoring = worker(home.home, 'restore', archive)
    try:
        wait_for(restoring, 'SWAPPING')  # journal written, the first item already moved away
        assert home.journal.exists()
        for attempt in (lambda: ops.prepare(home.home, 'LOCAL'), lambda: ops.restore(home, archive), lambda: ops.recover_restore(home)):
            with pytest.raises(ops.OpsError, match='używany przez inny proces'):
                attempt()
        restoring.stdin.write('\n')
        restoring.stdin.flush()
        wait_for(restoring, 'RESTORED')
    finally:
        restoring.communicate(timeout=30)
    lay, _ = ops.prepare(home.home, 'LOCAL')  # free again once the owner finished
    assert users(lay) == {'admin', 'marker'} and not lay.journal.exists()


def test_process_killed_mid_restore_releases_the_lock_and_the_next_one_completes_the_journal(home, archive):
    restoring = worker(home.home, 'restore', archive)
    wait_for(restoring, 'SWAPPING')
    restoring.stdin.write('die\n')
    restoring.stdin.flush()
    assert restoring.wait(30) == 9 and home.journal.exists()
    lay, _ = ops.prepare(home.home, 'LOCAL')  # takes the lock over and rolls the journal forward
    assert not lay.journal.exists() and users(lay) == {'admin', 'marker'} and ops.diagnostics(lay)['ok']


def test_running_application_keeps_maintenance_out_and_the_lock_is_reentrant_in_process(home, archive):
    app = worker(home.home, 'hold')
    try:
        wait_for(app, 'LOCKED')
        with pytest.raises(ops.OpsError, match='używany przez inny proces'):
            ops.prepare(home.home, 'LOCAL')
        with pytest.raises(ops.OpsError, match='używany przez inny proces'):
            ops.restore(home, archive)
        app.stdin.write('\n')
        app.stdin.flush()
    finally:
        app.communicate(timeout=30)
    with ops.home_lock(home):  # the owner itself (e.g. the application at start-up) may prepare inside its lock
        lay, _ = ops.prepare(home.home, 'LOCAL')
        assert ops.holds_home(lay)
    assert not ops.holds_home(home)
