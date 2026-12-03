"""PF-008: HTTP latency of the dashboard on a real Uvicorn server — alone, with 4 concurrent users, during imports and
during backups. Synthetic DEMO workspace with an enlarged schedule; nothing leaves 127.0.0.1.

    python tools/bench_http.py [--tasks 2000] [--rounds 20] [--users 4] [--page dashboard|schedule|flow|home|stats] [--markdown ...]

Runs against whatever `project_flow` is importable (use PYTHONPATH to compare two trees). Prints a Markdown table.
"""
from __future__ import annotations

import argparse
import re
import socket
import statistics
import sys
import tempfile
import threading
import time
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import httpx
import uvicorn

from project_flow import demo, ops
from project_flow.store import connect, ingest_project
from project_flow.web.app import WebConfig, create_app
from project_flow.web.demo_setup import prepare_demo

PASSWORD = 'Bench-Haslo-2026-x'


def schedule(tasks: int, variant: int = 0) -> dict:
    data = demo.base_data()
    for n in range(tasks):
        data['Tasks'].append([demo.PROJECT, f'B-{n:05d}', f'Zadanie syntetyczne {n} wariant {variant}', 'Automatyka', 'Automation lead',
                              'TODO', '2026-12-%02d' % (1 + n % 28), '2026-11-27', None, None, None, 'NO'])
    return data


def free_port() -> int:
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]


def login(base: str, username: str) -> httpx.Client:
    client = httpx.Client(base_url=base, follow_redirects=False, timeout=120)
    token = re.search(r'name="csrf" value="([^"]+)"', client.get('/login').text).group(1)
    assert client.post('/login', data={'username': username, 'password': PASSWORD, 'csrf': token}).status_code == 303
    return client


def timed(client: httpx.Client, url: str) -> float:
    start = time.perf_counter()
    r = client.get(url)
    assert r.status_code == 200, r.status_code
    return (time.perf_counter() - start) * 1000


def summary(samples: list[float]) -> str:
    samples = sorted(samples)
    p95 = samples[min(len(samples) - 1, int(round(0.95 * (len(samples) - 1))))]
    return f'{statistics.median(samples):.0f} / {p95:.0f} / {samples[-1]:.0f}'


def main(argv=None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument('--tasks', type=int, default=2000)
    p.add_argument('--rounds', type=int, default=20)
    p.add_argument('--users', type=int, default=4, help='Sprint 10: concurrent users (sessions of the four role accounts, cycled)')
    p.add_argument('--markdown', type=Path)
    p.add_argument('--page', default='dashboard', choices=('dashboard', 'schedule', 'flow', 'home', 'stats', 'tasks', 'projects', 'search'),
                   help='Sprint 11: the measured page (Gantt, relation map, Pulpit, statistics)')
    args = p.parse_args(argv)
    base_dir = Path(tempfile.mkdtemp(prefix='pf-bench-'))
    ws = prepare_demo(base_dir, password=PASSWORD)
    demo.write_workbook(ws['root'] / demo.SOURCE, schedule(args.tasks))
    conn = connect(ws['data_db'])
    ingest_project(conn, ws['root'], demo.PROJECT, date(2026, 11, 28), demo.REPORT_NOW)
    conn.close()
    port = free_port()
    cfg = WebConfig(data_db=ws['data_db'], auth_db=ws['auth_db'], root=ws['root'], clock=lambda: demo.REPORT_NOW,
                    allowed_hosts=('127.0.0.1',), demo=True)
    server = uvicorn.Server(uvicorn.Config(create_app(cfg), host='127.0.0.1', port=port, log_level='warning'))
    threading.Thread(target=server.run, daemon=True).start()
    while not server.started:
        time.sleep(0.05)
    url = {'home': '/home', 'stats': '/stats', 'tasks': '/tasks', 'projects': '/projects', 'search': '/search?q=B-01'}.get(args.page, f'/p/{demo.PROJECT}/{args.page}')
    base = f'http://127.0.0.1:{port}'
    results = {}
    pm = login(base, 'kierownik')
    timed(pm, url)  # warm-up
    results['1 użytkownik (kierownik), kolejno'] = [timed(pm, url) for _ in range(args.rounds)]

    def wave(clients, rounds):
        out, lock = [], threading.Lock()

        def run(c):
            for _ in range(rounds):
                t = timed(c, url)
                with lock:
                    out.append(t)
        threads = [threading.Thread(target=run, args=(c,)) for c in clients]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        return out
    names = ('kierownik',) if args.page == 'stats' else ('kierownik', 'automatyk', 'zakupy', 'monter')  # statistics: coordinators only
    users = [login(base, names[i % len(names)]) for i in range(args.users)]
    results[f'{args.users} użytkowników równolegle'] = wave(users, max(5, args.rounds // 2))

    def background(job, stop):
        while not stop.is_set():
            job()
    admin = login(base, 'admin')
    variant = [0]

    def import_job():  # a changed schedule each time: NEW snapshot, change detection, routing (the heavy path)
        variant[0] += 1
        demo.write_workbook(ws['root'] / demo.SOURCE, schedule(args.tasks, variant[0]))
        page = admin.get(f'/admin/sources?project={demo.PROJECT}').text
        token = re.search(r'name="csrf" value="([^"]+)"', page).group(1)
        admin.post(f'/admin/projects/{demo.PROJECT}/refresh', data={'csrf': token})
    lay = SimpleNamespace(data_db=ws['data_db'], auth_db=ws['auth_db'], config=ws['root'] / 'no-config.json', projects=ws['root'] / 'projects',
                          backups=base_dir / 'backups', journal=base_dir / 'no-journal')

    def backup_job():
        ops.backup(lay, 'BENCH', keep=2)
    for label, job in (('kierownik podczas importów (administrator odświeża w pętli)', import_job),
                       ('kierownik podczas kopii zapasowych w pętli', backup_job)):
        stop = threading.Event()
        worker = threading.Thread(target=background, args=(job, stop))
        worker.start()
        time.sleep(0.5)
        results[label] = [timed(pm, url) for _ in range(args.rounds)]
        stop.set()
        worker.join()
    server.should_exit = True
    lines = [f'Strona `{url}`, {args.tasks + 8} zadań, Uvicorn 127.0.0.1, Python {sys.version.split()[0]}.',
             '', '| Scenariusz | mediana / p95 / maks. [ms] | próbki |', '|---|---:|---:|']
    lines += [f'| {k} | {summary(v)} | {len(v)} |' for k, v in results.items()]
    text = '\n'.join(lines) + '\n'
    print(text)
    if args.markdown:
        args.markdown.write_text(text, encoding='utf-8')
    time.sleep(0.5)  # the server thread closes its databases
    import shutil
    shutil.rmtree(base_dir, ignore_errors=True)  # synthetic workspace only (tempfile.mkdtemp above)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
