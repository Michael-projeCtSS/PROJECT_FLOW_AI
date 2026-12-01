"""Start the local web application: python -m project_flow.web [--demo]

Listens on 127.0.0.1 only unless --allow-remote is given explicitly. No sending, no source modification.
"""
from __future__ import annotations

import argparse
import getpass
import os
import functools
import sys
from pathlib import Path

from .. import demo
from ..store import DEFAULT_DB
from . import auth
from .app import WebConfig, create_app
from .demo_setup import prepare_demo

LOCAL_HOSTS = ('127.0.0.1', 'localhost', '::1')
DEFAULT_PORT = 8765
print = functools.partial(print, flush=True)  # visible immediately when stdout is a pipe


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description='ProjectFlow AI — local web application (read-only, no sending)')
    p.add_argument('--demo', action='store_true', help='fresh synthetic workspace in runtime/demo (DEMO-C, DEMO-A)')
    p.add_argument('--demo-management', action='store_true', help='Sprint 10: the management demo (DEMO-F) in an isolated --home')
    p.add_argument('--local', action='store_true', help='persistent LOCAL mode (home: --home, PROJECTFLOW_HOME or %%LOCALAPPDATA%%/ProjectFlowAI)')
    p.add_argument('--test-mode', action='store_true', help='persistent TEST mode in its own home (marked in the UI)')
    p.add_argument('--home', type=Path, default=None)
    p.add_argument('--data-db', type=Path, default=DEFAULT_DB)
    p.add_argument('--auth-db', type=Path, default=Path('runtime/web_auth.sqlite'))
    p.add_argument('--root', type=Path, default=Path('fixtures'))
    p.add_argument('--host', default='127.0.0.1')
    p.add_argument('--port', type=int, default=None, help='port (default 8765; LOCAL/TEST: config.json)')
    p.add_argument('--allow-remote', action='store_true', help='required to listen on a non-loopback address')
    p.add_argument('--add-user', metavar='USERNAME', help='create a local user (password prompted or PROJECTFLOW_NEW_PASSWORD)')
    p.add_argument('--display-name', default='')
    p.add_argument('--project-role', action='append', default=[], metavar='PROJECT:ROLE')
    p.add_argument('--admin', action='store_true')
    p.add_argument('--stdio-log', type=Path, default=None, help='Sprint 10: write console output to this file (used by the launcher)')
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.stdio_log:
        from .. import runtime_control
        runtime_control.redirect_stdio(args.stdio_log)
    if args.host not in LOCAL_HOSTS and not args.allow_remote:
        print('Odmowa: aplikacja nasłuchuje domyślnie tylko na 127.0.0.1 (użyj --allow-remote świadomie).', file=sys.stderr)
        return 2
    if args.add_user:
        password = os.environ.get('PROJECTFLOW_NEW_PASSWORD') or getpass.getpass('Hasło (min. 10 znaków): ')
        projects = dict(item.split(':', 1) for item in args.project_role)
        from .. import control, ops
        conn = auth.connect(ops.Layout(args.home).auth_db if args.home else args.auth_db)
        control.console_create_user(conn, args.add_user, args.display_name or args.add_user, password,  # A01: issuer 'console'
                                    'ADMIN' if args.admin else 'USER', projects)
        conn.close()
        print(f'Utworzono użytkownika {args.add_user}.')
        return 0
    if args.local or args.test_mode:
        return run_local(args)
    if args.demo_management:
        return run_management_demo(args)
    from .. import runtime_control
    try:  # Sprint 10 (P0 login): a busy port is never shared — a second server would print its accounts and then fail to
        # bind, while the browser keeps talking to the previous session (or another installation) with other passwords
        port = runtime_control.choose_port(args.host, args.port or DEFAULT_PORT)
    except runtime_control.ControlError as exc:
        print(f'Uruchomienie wstrzymane: {exc}', file=sys.stderr)
        return 2
    if port != (args.port or DEFAULT_PORT):
        print(f'Port {args.port or DEFAULT_PORT} jest zajęty (inna aplikacja albo poprzednia demonstracja) — ta sesja używa portu {port}.')
    if args.demo:
        ws = prepare_demo(Path('runtime/demo'), password=os.environ.get('PROJECTFLOW_DEMO_PASSWORD') or None,
                        include_demo_d=True)
        cfg = WebConfig(data_db=ws['data_db'], auth_db=ws['auth_db'], root=ws['root'], clock=lambda: demo.REPORT_NOW,
                        demo=True, bind_host=args.host, scheduler_thread=True, demo_accounts=dict(ws['users']))
        print(f"Tryb demonstracyjny — dane syntetyczne w {ws['workdir']}")
        if os.environ.get('PROJECTFLOW_DEMO_PASSWORD'):
            print('Konta demo: ' + ', '.join(ws['users']) + ' (hasło z PROJECTFLOW_DEMO_PASSWORD)')
        else:
            print('Konta demo (hasła jednorazowe dla TEJ sesji; lista kont jest też na stronie logowania):')
            for user, password in ws['users'].items():
                print(f'  {user:10s} {password}')
    else:
        cfg = WebConfig(data_db=args.data_db, auth_db=args.auth_db, root=args.root, bind_host=args.host)
    print(f'Otwórz w przeglądarce: http://{args.host}:{port}/')
    import uvicorn
    uvicorn.run(create_app(cfg), host=args.host, port=port, log_level='warning')
    return 0


def observe_stop(app, server) -> None:
    """Sprint 10: the console log says WHY the server stopped — the launcher's control request or a signal (name)."""
    import signal

    def request_shutdown():
        print('Zatrzymanie serwera: żądanie launchera (token sterujący).')
        server.should_exit = True
    original = server.handle_exit

    def handle_exit(sig, frame):
        try:
            name = signal.Signals(sig).name
        except ValueError:
            name = str(sig)
        print(f'Zatrzymanie serwera: sygnał {name}.')
        original(sig, frame)
    app.state.request_shutdown = request_shutdown
    server.handle_exit = handle_exit  # uvicorn installs self.handle_exit when it starts serving


def run_management_demo(args) -> int:
    """Sprint 10 / ETAP I: DEMO-F as a presentation — synthetic data in its own directory (marker .pf-demo), the DEMO
    banner, the business clock of the scenario, 127.0.0.1 only, launcher control channel; never a LOCAL directory."""
    import secrets

    from .. import demo_f, ops, runtime_control
    from .admin import APP_VERSION
    home = args.home or (ops.default_home().parent / 'ProjectFlowAI-Demo')
    try:
        if not demo_f.is_demo_home(home):
            print('Przygotowanie demonstracji (dane syntetyczne DEMO-F)…')
            demo_f.prepare_home(home)
        lay, conf = ops.prepare(home, 'LOCAL')
        port = runtime_control.choose_port('127.0.0.1', args.port or 8790)
    except (demo_f.DemoError, ops.OpsError, runtime_control.ControlError) as exc:
        print(f'Uruchomienie wstrzymane: {exc}', file=sys.stderr)
        return 2
    token = secrets.token_urlsafe(24)
    accounts = demo_f.accounts()  # every account of the scenario with the password it sets (verified again in create_app)
    cfg = WebConfig(data_db=lay.data_db, auth_db=lay.auth_db, root=lay.root, clock=lambda: demo_f.NOW, demo=True, mode='DEMO', home=lay.home,
                    control_token=token, instance=runtime_control.fingerprint(conf.get('instance_id', '')), demo_accounts=accounts)
    import uvicorn
    app = create_app(cfg)
    server = uvicorn.Server(uvicorn.Config(app, host='127.0.0.1', port=port, log_level='warning'))
    observe_stop(app, server)
    runtime_control.write_runtime(lay.home, port=port, host='127.0.0.1', version=APP_VERSION, mode='DEMO', instance_id=conf.get('instance_id', ''),
                                  token=token)
    print(f'Demonstracja: http://127.0.0.1:{port}/ (dane syntetyczne, konta na stronie logowania)')
    try:
        server.run()
    finally:
        runtime_control.clear_runtime(lay.home, token)
    return 0


def run_local(args) -> int:
    """Sprint 08 / ETAP F startup: finish an interrupted restore, validate config, back up before migrations, migrate,
    lock the home, automatic backup when due, retention, first-run code when no administrator exists."""
    import atexit
    import secrets

    from .. import ops
    mode = 'TEST' if args.test_mode else 'LOCAL'
    home = args.home or (ops.default_home() if mode == 'LOCAL' else ops.default_home() / 'test')
    try:
        ops.acquire_home(ops.Layout(home))  # PF-007: held for the process lifetime (released by the OS on exit)
        lay, conf = ops.prepare(home, mode)
        ops.mark_running(lay)
    except ops.OpsError as exc:
        print(f'Uruchomienie wstrzymane: {exc}', file=sys.stderr)
        return 2
    atexit.register(lambda: lay.lock.unlink(missing_ok=True))
    if ops.auto_backup_due(lay, conf):
        print(f'Automatyczna kopia zapasowa: {ops.backup(lay, "AUTO").name}')
    ops.apply_retention(lay)
    from .. import runtime_control
    conn = auth.connect(lay.auth_db)
    token = runtime_control.setup_token(os.environ.get('PROJECTFLOW_SETUP_TOKEN')) if ops.setup_needed(conn) else None
    conn.close()
    try:  # Sprint 10: a busy port never stops a foreign process — the next free one is used and published in runtime.json
        port = runtime_control.choose_port(conf['host'], args.port or conf['port'])
    except runtime_control.ControlError as exc:
        print(f'Uruchomienie wstrzymane: {exc}', file=sys.stderr)
        return 2
    control_token = secrets.token_urlsafe(24)
    from .admin import APP_VERSION
    cfg = WebConfig(data_db=lay.data_db, auth_db=lay.auth_db, root=lay.root, bind_host=conf['host'], mode=mode, home=lay.home,
                    setup_token=token, scheduler_thread=conf['scheduler_thread'], control_token=control_token,
                    instance=runtime_control.fingerprint(conf.get('instance_id', '')))
    print(f'Tryb {mode} — dane trwałe w {lay.home} (kopie: {lay.backups}, dziennik: {lay.logs})')
    if token:
        if os.environ.get('PROJECTFLOW_SETUP_TOKEN'):  # the launcher shows its own code: not repeated in the log file
            print('Pierwsze uruchomienie: otwórz stronę i podaj kod pokazany przez launcher (ważny do utworzenia administratora).')
        else:
            print(f'Pierwsze uruchomienie: otwórz stronę i podaj kod {token} (ważny do utworzenia administratora).')
    print(f"Otwórz w przeglądarce: http://{conf['host']}:{port}/")
    import uvicorn
    app = create_app(cfg)
    server = uvicorn.Server(uvicorn.Config(app, host=conf['host'], port=port, log_level='warning'))
    observe_stop(app, server)
    runtime_control.write_runtime(lay.home, port=port, host=conf['host'], version=APP_VERSION, mode=mode,
                                  instance_id=conf.get('instance_id', ''), token=control_token)
    try:
        server.run()
    finally:
        runtime_control.clear_runtime(lay.home, control_token)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
