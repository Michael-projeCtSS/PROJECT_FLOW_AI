"""Sprint 11: real screenshots for the built-in help and the sprint report, taken from the management demo (DEMO-F,
synthetic data) in a local headless Chrome/Edge — never from customer data.

Run: python tools/help_screenshots.py [--out project_flow/web/static/help] [--report-dir docs/screenshots/sprint11]
Help images: 1366×768, light theme, JPEG (static/help/<topic shot>.jpg). Report images: light + dark of the key screens."""
from __future__ import annotations

import argparse
import base64
import importlib.util
import socket
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
spec = importlib.util.spec_from_file_location('browser_smoke', ROOT / 'tools' / 'browser_smoke.py')
smoke = importlib.util.module_from_spec(spec)
spec.loader.exec_module(smoke)

PID = 'WTP-P1'
SHOTS = {  # help shot name: (account, page)
    'home': ('f-automatyk', '/home'),
    'tasks': ('f-automatyk', '/tasks'),
    'project': ('f-kierownik', f'/p/{PID}/dashboard'),
    'schedule': ('f-kierownik', f'/p/{PID}/schedule'),
    'map': ('f-kierownik', f'/p/{PID}/flow?view=tasks&focus=Monta%C5%BC'),
    'impact': ('f-kierownik', f'/p/{PID}/impact?kind=material&key=009101'),
    'stats': ('f-kierownik', '/stats'),
    'documents': ('f-elektryk', f'/p/{PID}/documents'),
    'devices': ('f-akpia', f'/p/{PID}/cards'),
    'admin': ('admin', '/admin'),
    'sources': ('admin', f'/admin/sources?project={PID}'),
}
REPORT = ('home', 'schedule', 'map', 'impact', 'stats')


def serve(app):
    import uvicorn
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        port = s.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, host='127.0.0.1', port=port, log_level='warning'))
    threading.Thread(target=server.run, daemon=True).start()
    for _ in range(400):
        if server.started:
            break
        time.sleep(0.05)
    return server, f'http://127.0.0.1:{port}'


def shoot(b, path: Path, quality: int = 82) -> None:
    data = b.call('Page.captureScreenshot', format='jpeg', quality=quality, captureBeyondViewport=False)['data']
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(base64.b64decode(data))


def main(argv: list[str] | None = None) -> int:
    from project_flow import demo_f, ops
    from project_flow.web.app import WebConfig, create_app
    p = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    p.add_argument('--out', type=Path, default=ROOT / 'project_flow/web/static/help')
    p.add_argument('--report-dir', type=Path, default=ROOT / 'docs/screenshots/sprint11')
    a = p.parse_args(argv)
    executable = smoke.find_browser()
    if not executable:
        print('Brak przeglądarki Chrome/Edge.', file=sys.stderr)
        return 2
    home = Path(tempfile.mkdtemp()) / 'ProjectFlowAI-Demo'
    demo_f.prepare_home(home)
    lay, _ = ops.prepare(home, 'LOCAL')
    app = create_app(WebConfig(data_db=lay.data_db, auth_db=lay.auth_db, root=lay.root, clock=lambda: demo_f.NOW, demo=True, mode='DEMO',
                               home=lay.home, demo_accounts=demo_f.accounts()))
    server, base = serve(app)
    passwords = demo_f.accounts()
    try:
        by_user: dict[str, list[str]] = {}
        for name, (user, _) in SHOTS.items():
            by_user.setdefault(user, []).append(name)
        for user, names in by_user.items():
            b = smoke.Browser(executable)
            try:
                assert smoke.login(b, base, user, passwords[user]), user
                b.js("localStorage.setItem('pf.intro.done', '1')")
                for name in names:
                    for theme in ('light', 'dark') if name in REPORT else ('light',):
                        b.viewport(1366, 768, False)
                        b.theme(theme)
                        status = b.goto(base + SHOTS[name][1])
                        time.sleep(0.4)  # charts and the Gantt render after load
                        errors = b.errors()
                        if status != 200 or errors:
                            raise SystemExit(f'{name}: HTTP {status} {errors}')
                        if theme == 'light':
                            shoot(b, a.out / f'{name}.jpg')
                        if name in REPORT:
                            shoot(b, a.report_dir / f'{name}_{theme}.jpg')
                        print(f'{name} ({theme}): OK')
            finally:
                b.close()
    finally:
        server.should_exit = True
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
