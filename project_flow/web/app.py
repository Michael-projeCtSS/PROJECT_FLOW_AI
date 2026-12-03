"""P04 local web application (FastAPI + Jinja2): read-only views over the existing backend.

Security: 127.0.0.1 by default (see __main__), trusted Host header, server-side sessions (HttpOnly, SameSite=Strict),
CSRF token on every POST, backend ACL per project and view (role never taken from the request), strict CSP without
inline scripts, autoescaped templates, parameterised SQL, no endpoints that send messages or modify sources.
"""
from __future__ import annotations

import hashlib
import json
import platform
import re
import secrets
import sqlite3
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Iterator
from urllib.parse import parse_qs, quote

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .. import reports
from ..store import connect as connect_data
from .. import approvals, automate, connect, control, scheduler
from . import auth, data, demo_accounts
from .i18n import change_text, column, dept_tone, error_text, initials, plural, t, tone

HERE = Path(__file__).parent
LOGIN_TOKEN = re.compile(r'[A-Za-z0-9_-]{43}')  # secrets.token_urlsafe(32)
STALE_LOGIN = ('Strona logowania była nieaktualna — otwarta wcześniej, w innej karcie albo przed ponownym uruchomieniem aplikacji. '
               'Zaloguj się ponownie.')


def cookie_names(cfg: 'WebConfig') -> tuple[str, str]:
    """Gate 1 / P0: browsers share cookies between the ports of one host, so two instances (LOCAL and the management demo
    of the launcher) replaced each other's session and login form. The names belong to one instance — its identity and its
    account database, where the sessions live: stable across restarts, opaque (a hash, no path)."""
    key = hashlib.sha256(f'{cfg.instance}|{Path(cfg.auth_db).resolve()}'.encode('utf-8')).hexdigest()[:12]
    return f'pf_session_{key}', f'pf_login_{key}'
CSP = ("default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; font-src 'self'; "
       "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'; object-src 'none'")
# Sprint 11: the main menu has the natural categories of the day (MAIN_NAV); everything about one project lives in the
# project's tabs (NAV). A tab fed by a specific source type is shown only when the project has such a source (no empty
# screens); secondary views stay one click away under "Więcej". Existing URLs are kept.
MAIN_NAV = (('/home', 'Pulpit', 'home', 'home'), ('/projects', 'Projekty', 'folder', 'projects'), ('/tasks', 'Moje zadania', 'check', 'tasks'),
            ('/info', 'Informacje', 'bell', 'info'))
NAV = (('dashboard', 'Przegląd', 'home', ()), ('schedule', 'Harmonogram', 'calendar', ()), ('project', 'Zadania', 'check', ()),
       ('documents', 'Dokumentacja', 'file', ()), ('materials', 'Materiały', 'package', ()),
       ('cards', 'Urządzenia', 'grid', ('Equipment', 'IO List')), ('tests', 'FAT/SAT', 'shield', ('Commissioning',)),
       ('changes', 'Zmiany', 'copy', ()), ('flow', 'Powiązania', 'flow', ()))
MORE_NAV = (('my-tasks', 'Moje zadania w projekcie', 'check'), ('extra-tasks', 'Zadania dodatkowe', 'check'),
            ('notifications', 'Centrum informacji', 'bell'), ('impact', 'Analiza wpływu', 'alert'), ('reports', 'Raporty', 'chart'),
            ('history', 'Historia zmian', 'clock'), ('reminders', 'Przypomnienia', 'clock'), ('data-sources', 'Źródła danych', 'database'),
            ('assistant', 'Asystent', 'message'))
INFO_KEYS = ('info', 'notifications', 'approvals', 'mail')  # pages that belong to "Informacje" in the main menu
ADMIN_NAV = (  # (group, ((href, label, icon, active key), ...))
    ('Organizacja', (('/admin/settings', 'Ustawienia organizacji', 'settings', 'admin-settings'), ('/admin/organization', 'Działy', 'grid', 'admin-org'),
                     ('/admin/dictionaries', 'Słowniki', 'copy', 'admin-dictionaries'), ('/admin/policies', 'Polityki dostępu', 'shield', 'admin-policies'))),
    ('Ludzie i dostęp', (('/admin/users', 'Użytkownicy', 'user', 'admin-users'), ('/admin/access-requests', 'Wnioski o dostęp', 'check', 'admin-access'))),
    ('Projekty i dane', (('/admin/projects', 'Projekty', 'folder', 'admin-projects'), ('/admin/sources', 'Źródła danych', 'file', 'admin-sources'),
                         ('/admin/templates', 'Szablony importu', 'copy', 'admin-templates'),
                         ('/admin/source-locations', 'Lokalizacje źródeł', 'folder', 'admin-locations'))),
    ('Automatyzacja', (('/admin/automation', 'Reguły automatyzacji', 'flow', 'admin-automation'),
                       ('/admin/scheduler', 'Harmonogram zadań', 'calendar', 'admin-scheduler'))),
    ('System', (('/admin/diagnostics', 'Centrum diagnostyki', 'database', 'admin-diagnostics'), ('/admin/integrations', 'Integracje', 'grid', 'admin-integrations'), ('/admin/operations', 'Operacje i kopie', 'database', 'admin-operations'),
                ('/admin/mail', 'Poczta — konfiguracja', 'mail', 'admin-mail'), ('/admin/ai', 'Dostawcy AI', 'settings', 'admin-ai'),
                ('/admin', 'Pulpit administratora', 'home', 'admin'), ('/admin/audit', 'Historia operacji', 'clock', 'admin-audit'))),
)


def project_nav(entry: dict | None) -> list[tuple[str, str, str]]:
    """Menu of a project: views whose required source type is missing are left out."""
    types = {s.get('type') for s in (entry or {}).get('extra_sources', [])}
    return [(key, label, ico) for key, label, ico, needs in NAV if not needs or types & set(needs)]


WEEKDAYS = ('poniedziałek', 'wtorek', 'środa', 'czwartek', 'piątek', 'sobota', 'niedziela')
MONTHS = ('stycznia', 'lutego', 'marca', 'kwietnia', 'maja', 'czerwca', 'lipca', 'sierpnia', 'września',
          'października', 'listopada', 'grudnia')


@dataclass
class WebConfig:
    data_db: Path
    auth_db: Path
    root: Path
    clock: Callable[[], datetime] = field(default=lambda: datetime.now(timezone.utc))  # business time (frozen in demo)
    security_clock: Callable[[], datetime] = field(default=lambda: datetime.now(timezone.utc))  # sessions: always real
    max_body: int = 64 * 1024  # bytes per form request (imports get their own limits)
    max_upload: int = 5 * 1024 * 1024 + 64 * 1024  # import wizard file upload (5 MB workbook + form overhead)
    secure_cookies: bool = False   # set True behind TLS
    allowed_hosts: tuple[str, ...] = ('127.0.0.1', 'localhost')
    session_hours: int = 8
    demo: bool = False
    bind_host: str = '127.0.0.1'
    scheduler_thread: bool = False  # background scheduler loop (start_demo / production); tests call tick() directly
    mode: str = ''                  # DEMO / LOCAL / TEST (Sprint 08 / ETAP F); '' = derived from `demo`
    home: Path | None = None        # LOCAL/TEST home directory (backups, diagnostics)
    setup_token: str | None = None  # first-run wizard code printed in the console while no administrator exists
    control_token: str | None = None  # Sprint 10: launcher control channel (runtime.json); None = no shutdown endpoint
    instance: str = ''              # fingerprint of the installation identity, answered by /healthz
    demo_accounts: dict = field(default_factory=dict)  # isolated demo only: {username: password} of THIS session (login page panel)
    install_dir: Path | None = None  # 0.3.0: installed program directory (None = detect from the runtime; source runs have none)

    def __post_init__(self):
        if not self.mode:
            self.mode = 'DEMO' if self.demo else 'LOCAL'
        if self.demo_accounts and not (self.demo and self.mode == 'DEMO'):
            raise ValueError('demo accounts are shown only in an isolated demo (never LOCAL, TEST or COMPANY)')


class LoginRequired(Exception):
    pass


class PasswordChangeRequired(Exception):
    pass


def polish_date(moment: datetime) -> str:
    local = reports.warsaw(moment)
    return f'{WEEKDAYS[local.weekday()]}, {local.day} {MONTHS[local.month - 1]} {local.year}'


def create_app(cfg: WebConfig) -> FastAPI:
    app = FastAPI(title='ProjectFlow AI', docs_url=None, redoc_url=None, openapi_url=None)
    templates = Jinja2Templates(directory=str(HERE / 'templates'))
    from .admin import APP_VERSION
    from .help_content import TIPS
    templates.env.globals.update(t=t, project_nav=project_nav, more_nav=MORE_NAV, admin_nav=ADMIN_NAV, main_nav=MAIN_NAV, info_keys=INFO_KEYS,
                                 tone=tone, dept_tone=dept_tone, initials=initials, column=column, help_tips=TIPS,
                                 change_text=change_text, plural=plural, app_version=APP_VERSION)
    templates.env.filters['label'] = t
    templates.env.filters['col'] = lambda v: f'{column(v)} ({v})' if column(v) != v else str(v)  # field name + its label
    templates.env.filters['errtext'] = error_text
    templates.env.filters['local'] = lambda v: reports.local_text(v) if v else ''  # UTC text -> Europe/Warsaw
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=list(cfg.allowed_hosts))
    app.mount('/static', StaticFiles(directory=str(HERE / 'static')), name='static')
    throttle = auth.LoginThrottle()
    SESSION_COOKIE, LOGIN_COOKIE = app.state.cookie_names = cookie_names(cfg)
    app.state.session_token = lambda request: request.cookies.get(SESSION_COOKIE)
    # Sprint 10: login page panel of the isolated demo — passwords checked against the database now (demo_accounts.py)
    demo_panel = demo_accounts.verified(cfg.auth_db, cfg.demo_accounts) if cfg.demo and cfg.demo_accounts else []

    @app.middleware('http')
    async def security_headers(request: Request, call_next):
        length = request.headers.get('content-length', '')
        limit = cfg.max_upload if request.url.path.endswith('/import/upload') else cfg.max_body
        if request.method in ('POST', 'PUT', 'PATCH', 'DELETE') and (not length.isdigit() or int(length) > limit):
            response = HTMLResponse('Żądanie jest zbyt duże lub nie ma określonej długości.', status_code=413 if length else 411)
        else:
            response = await call_next(request)
        response.headers.update({'Content-Security-Policy': CSP, 'X-Content-Type-Options': 'nosniff',
                                 'X-Frame-Options': 'DENY', 'Referrer-Policy': 'no-referrer',
                                 'Permissions-Policy': 'camera=(), microphone=(), geolocation=()',
                                 'Cross-Origin-Opener-Policy': 'same-origin'})
        if not request.url.path.startswith('/static/'):
            response.headers['Cache-Control'] = 'no-store'
        return response

    @contextmanager
    def dbs() -> Iterator[tuple[sqlite3.Connection, sqlite3.Connection]]:
        d, a = connect_data(cfg.data_db), auth.connect(cfg.auth_db)
        try:
            yield d, a
        finally:
            d.close()
            a.close()

    def user_of(request: Request, aconn: sqlite3.Connection, required: bool = True) -> dict | None:
        user = auth.session_user(aconn, request.cookies.get(SESSION_COOKIE), cfg.security_clock())
        request.state.user = user
        if user is None and required:
            raise LoginRequired()
        if user and user.get('must_change_password') and request.url.path not in ('/account/password', '/logout'):
            raise PasswordChangeRequired()
        return user

    def render(request: Request, name: str, ctx: dict, status: int = 200) -> HTMLResponse:
        user = getattr(request.state, 'user', None)
        base = {'user': user, 'demo': cfg.demo, 'today_text': polish_date(cfg.clock()),
                'now_local': reports.warsaw(cfg.clock()).strftime('%d.%m.%Y %H:%M'), 'csrf': user['csrf'] if user else '',
                'path': request.url.path, 'access': None, 'source': None, 'active': '', 'org_logo': getattr(app.state, 'org_logo_sha', None)}
        return templates.TemplateResponse(request, name, {**base, **ctx}, status_code=status)

    view_gate = threading.Lock()  # PF-008: see project_page
    app.state.view_gate = view_gate

    def project_page(request: Request, pid: str, active: str, builder: Callable[..., dict]) -> HTMLResponse:
        # PF-008: one project view is computed at a time. The projection is CPU-bound Python and sqlite3 releases the GIL
        # for every row, so parallel builds in the thread pool convoy on the GIL (4 parallel dashboards took ~3.5x the
        # time of 4 sequential ones); serialised, each waits at most for the builds ahead of it. Network/file-bound
        # handlers (imports, Graph, AI, backups) never take this lock.
        with view_gate, dbs() as (dconn, aconn):
            user = user_of(request, aconn)
            access = data.access_for(user, pid, cfg.root)
            ctx = builder(dconn, access, aconn) if getattr(builder, 'control', False) else builder(dconn, access)
            if 'source' not in ctx:  # (setdefault would compute a second projection even when the builder gave one)
                ctx['source'] = data.snapshot(dconn, access, cfg.clock())[0]
            return render(request, f'{active}.html', {'access': access, 'active': active, **ctx})

    # --- errors ---

    @app.exception_handler(LoginRequired)
    async def login_required(request: Request, exc: LoginRequired):
        if request.url.path.startswith('/api/'):
            return JSONResponse({'error': 'authentication required'}, status_code=401)
        return RedirectResponse('/login', status_code=303)

    @app.exception_handler(data.Forbidden)
    async def forbidden(request: Request, exc: data.Forbidden):
        if request.url.path.startswith('/api/'):
            return JSONResponse({'error': 'forbidden'}, status_code=403)
        return render(request, 'error.html', {'title': 'Brak dostępu',
                                              'message': 'Nie masz uprawnień do tego projektu lub widoku. '
                                                         'Jeśli to pomyłka, skontaktuj się z kierownikiem projektu.'}, 403)

    @app.exception_handler(PasswordChangeRequired)
    async def password_change_required(request: Request, exc: PasswordChangeRequired):
        if request.url.path.startswith('/api/'):
            return JSONResponse({'error': 'password change required'}, status_code=403)
        return RedirectResponse('/account/password', status_code=303)

    @app.exception_handler(control.AccessRequested)
    async def access_requested(request: Request, exc: control.AccessRequested):  # A01: a request, not an error
        return render(request, 'error.html', {'title': 'Wniosek czeka na zatwierdzenie',
                                              'message': f'{exc} Zatwierdza go inny administrator w „Wnioski o dostęp” (/admin/access-requests).'}, 202)

    @app.exception_handler(control.ControlError)
    @app.exception_handler(connect.ConnectError)
    @app.exception_handler(automate.AutomateError)
    @app.exception_handler(approvals.ApprovalError)
    async def control_error(request: Request, exc: Exception):
        return render(request, 'error.html', {'title': 'Nie można wykonać operacji', 'message': str(exc)}, 400)

    @app.exception_handler(data.RegistryError)
    async def registry_error(request: Request, exc: data.RegistryError):
        if request.url.path.startswith('/api/'):
            return JSONResponse({'error': 'project registry unavailable', 'code': str(exc)}, status_code=503)
        return render(request, 'error.html', {'title': 'Konfiguracja projektów jest uszkodzona',
                                              'message': f'Rejestr projektów nie przeszedł walidacji ({exc}). Dane projektów nie są '
                                                         'wyświetlane, dopóki administrator nie poprawi konfiguracji.'}, 503)

    @app.exception_handler(StarletteHTTPException)
    async def http_error(request: Request, exc: StarletteHTTPException):
        if request.url.path.startswith(('/api/', '/static/')) or exc.status_code not in (404, 405):
            return JSONResponse({'error': exc.detail}, status_code=exc.status_code)
        if not hasattr(request.state, 'user'):  # no route ran: who is asking decides between the application and the login
            with dbs() as (_, aconn):
                try:
                    user_of(request, aconn, required=False)
                except PasswordChangeRequired:
                    request.state.user = None
        return render(request, 'error.html', {'title': 'Nie znaleziono strony',
                                              'message': 'Ten adres nie istnieje w aplikacji ProjectFlow.'}, exc.status_code)

    # --- authentication ---

    def login_form(request: Request, error: str = '', status: int = 200, username: str = '') -> HTMLResponse:
        # Gate 1 / P0: one token per browser for this instance — a second tab or a refresh no longer invalidates a form
        # opened earlier (double-submit check unchanged: the form value must equal this instance's cookie)
        current = request.cookies.get(LOGIN_COOKIE, '')
        token = current if LOGIN_TOKEN.fullmatch(current) else secrets.token_urlsafe(32)
        panel = []
        if cfg.demo and demo_panel:
            with dbs() as (_, aconn):
                panel = demo_accounts.current(aconn, demo_panel)
        response = render(request, 'login.html', {'login_csrf': token, 'error': error, 'demo_panel': panel, 'username': username}, status)
        response.set_cookie(LOGIN_COOKIE, token, httponly=True, samesite='strict', secure=cfg.secure_cookies, path='/login')
        return response

    @app.get('/login')
    def login_page(request: Request):
        with dbs() as (_, aconn):
            if user_of(request, aconn, required=False):
                return RedirectResponse('/', status_code=303)
        request.state.user = None
        return login_form(request)

    @app.post('/login')
    async def login_submit(request: Request):
        form = {k: v[0] for k, v in parse_qs((await request.body()).decode('utf-8', 'replace')).items()}
        username = form.get('username', '').strip().lower()[:40]  # logins are lowercase (control.USERNAME); copied spaces do not matter
        if not auth.same(form.get('csrf'), request.cookies.get(LOGIN_COOKIE)):
            # Gate 1 / P0: nothing is authenticated. Already logged in (another tab) -> into the application; otherwise the
            # login form again with a new token and a clear message — never an error page in the application shell.
            with dbs() as (_, aconn):
                if user_of(request, aconn, required=False):
                    return RedirectResponse('/', status_code=303)
            request.state.user = None
            return login_form(request, STALE_LOGIN, 403, username if control.USERNAME.fullmatch(username) else '')
        if throttle.blocked(username):
            return login_form(request, 'Zbyt wiele nieudanych prób. Spróbuj ponownie za kilka minut.', 429)
        with dbs() as (_, aconn):
            user_id = auth.authenticate(aconn, username, form.get('password', ''))
            if user_id is None:
                throttle.fail(username)
                return login_form(request, 'Nieprawidłowy login lub hasło.', 401, username if control.USERNAME.fullmatch(username) else '')
            throttle.clear(username)
            token = auth.new_session(aconn, user_id, cfg.security_clock(), cfg.session_hours)
        response = RedirectResponse('/', status_code=303)
        response.set_cookie(SESSION_COOKIE, token, httponly=True, samesite='strict', secure=cfg.secure_cookies,
                            max_age=cfg.session_hours * 3600, path='/')
        response.delete_cookie(LOGIN_COOKIE, path='/login')
        return response

    @app.post('/logout')
    async def logout(request: Request):
        form = {k: v[0] for k, v in parse_qs((await request.body()).decode('utf-8', 'replace')).items()}
        with dbs() as (_, aconn):
            user = user_of(request, aconn)
            if not auth.same(form.get('csrf'), user['csrf']):
                return render(request, 'error.html', {'title': 'Nieprawidłowe żądanie',
                                                      'message': 'Odśwież stronę i spróbuj ponownie.'}, 403)
            auth.end_session(aconn, request.cookies.get(SESSION_COOKIE))
        response = RedirectResponse('/login', status_code=303)
        response.delete_cookie(SESSION_COOKIE, path='/')
        return response

    # --- Sprint 10: launcher control channel (docs/DEPLOYMENT_ARCHITECTURE.md) ---

    @app.get('/healthz')
    def healthz():
        """Readiness for the launcher: both databases answer; no login, no project data, no secrets."""
        from .admin import APP_VERSION
        try:
            with dbs() as (d, a):
                d.execute('SELECT 1').fetchone()
                a.execute('SELECT 1').fetchone()
        except Exception:  # noqa: BLE001 - not ready
            return JSONResponse({'status': 'starting', 'app': 'ProjectFlow AI'}, status_code=503)
        return JSONResponse({'status': 'ok', 'app': 'ProjectFlow AI', 'version': APP_VERSION, 'mode': cfg.mode, 'instance': cfg.instance})

    @app.post('/__ops/shutdown')
    def ops_shutdown(request: Request):
        if not cfg.control_token:
            raise StarletteHTTPException(status_code=404)
        if not secrets.compare_digest(request.headers.get('x-pf-control', ''), cfg.control_token):
            return JSONResponse({'error': 'forbidden'}, status_code=403)
        stop = getattr(app.state, 'request_shutdown', None)
        if stop is None:
            return JSONResponse({'error': 'not running under the launcher'}, status_code=409)
        stop()
        return JSONResponse({'status': 'stopping'}, status_code=202)

    # --- navigation ---

    @app.get('/')
    def home(request: Request):
        with dbs() as (_, aconn):
            user = user_of(request, aconn)
        # Sprint 11: everyone starts on the Pulpit (all projects); a technical administrator without project roles goes to
        # the administration area (project content stays isolated from them)
        target = '/admin' if user['system_role'] == 'ADMIN' and not user['projects'] else '/home'
        return RedirectResponse(target, status_code=303)

    @app.get('/switch')
    def switch(request: Request, project: str = ''):
        with dbs() as (_, aconn):
            user = user_of(request, aconn)
        data.access_for(user, project, cfg.root)
        return RedirectResponse(f'/p/{quote(project)}/dashboard', status_code=303)

    @app.get('/projects')
    def projects(request: Request):
        with view_gate, dbs() as (dconn, aconn):  # Sprint 12: one projection per project — the same queue as the project views (PF-008)
            user = user_of(request, aconn)
            meta = {p['project_id']: p for p in control.projects(aconn)}
            names = {pid: p['name'] for pid, p in meta.items()}
            today = reports.warsaw(cfg.clock()).date().isoformat()
            rows = []
            for entry in data.registry_projects(cfg.root):
                pid = entry['project_id']
                m = meta.get(pid, {})
                facts = {'status': m.get('status') or 'ACTIVE', 'manager': m.get('manager') or '', 'planned_end': m.get('planned_end') or ''}
                if pid in user['projects']:
                    access = data.access_for(user, pid, cfg.root)
                    src, state = data.snapshot(dconn, access, cfg.clock())
                    tasks = data.of(state, 'Task') if state else {}
                    rows.append({'project_id': pid, 'role': access.role, 'source': src, 'link': True, 'name': names.get(pid, ''), **facts,
                                 'overdue': sum(1 for f in tasks.values() if f.get('status') != 'DONE' and (f.get('due_date') or '9999') < today) if state else None,
                                 'open': sum(1 for f in tasks.values() if f.get('status') != 'DONE') if state else None,
                                 'blocked': sum(1 for k, f in (state or {}).items() if k[0] == 'Readiness'
                                                and f.get('readiness') == 'BLOCKED') if state else None,
                                 'workflow': bool(entry.get('workflow'))})
                elif user['system_role'] == 'ADMIN':
                    fake = data.Access(user, pid, '', entry)
                    rows.append({'project_id': pid, 'role': '', 'source': data.snapshot(dconn, fake, cfg.clock())[0], 'name': names.get(pid, ''), **facts,
                                 'link': False, 'open': None, 'blocked': None, 'workflow': bool(entry.get('workflow'))})
        return render(request, 'projects.html', {'rows': rows, 'active': 'projects', 'statuses': control.STATUS_LABELS})

    # --- project views ---

    @app.get('/p/{pid}/dashboard')
    def dashboard(request: Request, pid: str):
        def build(d, a, c):
            view = data.dashboard(d, cfg.root, a, cfg.clock(), conn_ctl=c)  # Sprint 09: role panels on the same projection
            return {'view': view, 'source': view['source']}  # PF-008: no second projection for the source banner
        build.control = True
        return project_page(request, pid, 'dashboard', build)

    def tasks_view(mine: bool, keep: dict | None = None):
        def build(d, a):
            src, state = data.snapshot(d, a, cfg.clock())
            if keep is not None:  # PF-008: the project page reuses this projection for its event list
                keep['state'] = state
            if state is None:
                return {'source': src, 'rows': None}
            ids = data.visible_tasks(state, a)
            if mine:
                own = a.departments if a.departments else set()
                ids = {i for i in ids if state[('Task', i)].get('department') in own}
            today = reports.warsaw(cfg.clock()).date()
            depts = sorted({state[('Task', i)].get('department', '') for i in ids})
            return {'source': src, 'rows': data.task_rows(state, ids, today, a), 'departments': depts, 'mine': mine}
        return build

    @app.get('/p/{pid}/project')
    def project_detail(request: Request, pid: str):
        def build(d, a):
            kept: dict = {}
            ctx = tasks_view(False, kept)(d, a)
            ctx['events'] = data.recent_events(d, kept['state'], a, cfg.clock(), 10)
            return ctx
        return project_page(request, pid, 'project', build)

    @app.get('/p/{pid}/my-tasks')
    def my_tasks(request: Request, pid: str, error: str = ''):
        def build(d, a, c):  # Sprint 09: the schedule tasks of the department + additional tasks created in the app
            from .workspace_views import extra_context
            return {**tasks_view(True)(d, a), **extra_context(d, c, a), 'error': error[:200]}
        build.control = True
        return project_page(request, pid, 'my-tasks', build)

    def flow_data(d, a):
        src, state = data.snapshot(d, a, cfg.clock())
        return src, (data.flow(state, a) if state else None)

    @app.get('/api/p/{pid}/flow')
    def flow_api(request: Request, pid: str):
        with dbs() as (dconn, aconn):
            user = user_of(request, aconn)
            access = data.access_for(user, pid, cfg.root)
            src, graph = flow_data(dconn, access)
        return JSONResponse({'project_id': pid, 'source_status': src['status'], **(graph or {'nodes': [], 'edges': []})})

    @app.get('/p/{pid}/documents')
    def documents(request: Request, pid: str):
        def build(d, a):
            src, state = data.snapshot(d, a, cfg.clock())
            return {'source': src, 'docs': data.documents(state, a) if state else None}
        return project_page(request, pid, 'documents', build)

    @app.get('/p/{pid}/notifications')
    def notifications(request: Request, pid: str, category: str = '', technical: str = ''):
        def build(d, a, c):  # Sprint 09 / ETAP I: the information center over the existing queues (no second system)
            from .. import reminders, workspace
            now = cfg.clock()
            ws = data.work(d, c, a, now, cards=False)
            queue = data.notifications(d, a, now)
            due = [{**r, 'at_local': reports.local_text(r['created_at'])} for r in reminders.for_role(d, pid, a.role)]
            groups = workspace.info_center(ws, queue, due, technical=bool(technical))
            counts = {k: sum(g['category'] == k for g in groups) for k in workspace.CATEGORIES}
            chosen = category if category in workspace.CATEGORIES else ''
            return {'items': queue, 'groups': [g for g in groups if not chosen or g['category'] == chosen], 'counts': counts,
                    'categories': workspace.CATEGORIES, 'category': chosen, 'technical': bool(technical), 'source': data.source_of_ws(ws)}
        build.control = True
        return project_page(request, pid, 'notifications', build)

    @app.get('/p/{pid}/history')
    def history(request: Request, pid: str):
        def build(d, a):
            src, state = data.snapshot(d, a, cfg.clock())
            return {'source': src, **data.history(d, a, state, cfg.clock())}
        return project_page(request, pid, 'history', build)

    @app.get('/p/{pid}/reports')
    def report_view(request: Request, pid: str, type: str = '', role: str | None = None, format: str = 'html'):
        with dbs() as (dconn, aconn):
            user = user_of(request, aconn)
            access = data.access_for(user, pid, cfg.root)
            rtype = type or ('daily' if access.is_pm else 'department')
            report = data.report(dconn, cfg.root, access, cfg.clock(), rtype, role)
            source = data.snapshot(dconn, access, cfg.clock())[0]
        if format in ('md', 'json'):
            body = reports.render(report, format)
            name = f"{pid}-{rtype}-{report['report_date_local']}.{format}"
            return Response(body, media_type='text/markdown; charset=utf-8' if format == 'md' else 'application/json',
                            headers={'Content-Disposition': f'attachment; filename="{name}"'})
        return render(request, 'reports.html', {'access': access, 'active': 'reports', 'report': report, 'rtype': rtype,
                                                'source': source, 'roles': sorted(set((access.entry.get('workflow') or {})
                                                                                      .get('departments', {}).values()))})

    # --- global ---

    @app.get('/search')
    def search(request: Request, q: str = ''):
        with view_gate, dbs() as (dconn, aconn):  # Sprint 12: 4 parallel searches convoyed on the GIL (p95 500 ms at 2000 tasks)
            user = user_of(request, aconn)
            results = data.search(dconn, cfg.root, user, q[:80], cfg.clock(), aconn)
        return render(request, 'search.html', {'q': q[:80], 'results': results, 'active': 'search'})

    @app.get('/settings')
    def settings(request: Request):
        with dbs() as (dconn, aconn):
            user = user_of(request, aconn)
            system = None
            if user['system_role'] == 'ADMIN':
                system = {'python': platform.python_version(), 'sqlite': sqlite3.sqlite_version, 'bind': cfg.bind_host,
                          'secure_cookies': cfg.secure_cookies, 'session_hours': cfg.session_hours, 'demo': cfg.demo,
                          'allowed_hosts': ', '.join(cfg.allowed_hosts),
                          'schema': dconn.execute('PRAGMA user_version').fetchone()[0],
                          'projects': [{'project_id': p['project_id'], 'workflow': bool(p.get('workflow')),
                                        'thresholds': reports.thresholds_for(p.get('workflow') or {})}
                                       for p in data.registry_projects(cfg.root)]}
        return render(request, 'settings.html', {'system': system, 'active': 'settings'})

    from .project_wizard_views import install as install_wizard
    install_wizard(app, cfg, dbs, user_of, render)  # before /admin/projects/{pid}: '/wizard' is not a project code
    from .admin import install as install_admin
    install_admin(app, cfg, dbs, user_of, render)
    from .org_views import install as install_org
    install_org(app, cfg, dbs, user_of, render)
    from .workspace_views import install as install_workspace
    install_workspace(app, cfg, dbs, user_of, render, project_page)
    from .home_views import install as install_home
    install_home(app, cfg, dbs, user_of, render, view_gate)
    from .planning_views import install as install_planning
    install_planning(app, cfg, dbs, user_of, render, project_page, view_gate)
    # one source of truth: migrate registry.json once into the control database, then serve the engine from it
    try:
        conn = auth.connect(cfg.auth_db)
        try:
            control.migrate_registry(conn, cfg.root)
        finally:
            conn.close()
        control.install_registry(cfg.auth_db, cfg.root)
        conn = auth.connect(cfg.auth_db)
        try:
            scheduler.ensure_default_jobs(conn, cfg.security_clock())  # at startup only (never on a GET), all disabled
        finally:
            conn.close()
    except Exception:  # broken legacy registry: project pages answer 503 until an administrator fixes it
        pass
    if cfg.scheduler_thread:
        _start_scheduler(app, cfg)
    return app


def _start_scheduler(app, cfg) -> None:
    """Daemon loop: one tick every 30 s (does nothing while the kill switch is on or no job is enabled)."""
    import threading
    stop = threading.Event()

    def loop() -> None:
        while not stop.wait(30):
            try:
                d, a = connect_data(cfg.data_db), auth.connect(cfg.auth_db)
                try:
                    scheduler.tick(a, d, cfg.root, now_real=cfg.security_clock(), now_business=cfg.clock(), owner='thread')
                finally:
                    d.close()
                    a.close()
            except Exception:  # a failing cycle must not kill the loop; run errors are recorded per job
                continue

    threading.Thread(target=loop, name='projectflow-scheduler', daemon=True).start()
    app.state.scheduler_stop = stop  # daemon thread: ends with the process; stop.set() ends it earlier
