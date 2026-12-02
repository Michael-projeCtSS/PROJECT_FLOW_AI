"""ProjectFlow Control web views. Every POST requires the session CSRF token; administrative actions require
system role ADMIN on the backend (also audited when denied). The technical administrator does not gain access
to project content. The organisation dashboard aggregates only projects the user manages."""
from __future__ import annotations

import platform
import sqlite3
from urllib.parse import parse_qs, quote

from fastapi import Query, Request
from fastapi.responses import RedirectResponse

from .. import connect, control, ops, reports
from ..workflow import ROLES
from . import auth, data

APP_VERSION = '0.3.0-beta.1'


def install(app, cfg, dbs, user_of, render) -> None:
    async def read_form(request: Request, user: dict) -> dict[str, list[str]]:
        body = await request.body()
        parsed = parse_qs(body[:cfg.max_body].decode('utf-8', 'replace'), keep_blank_values=True)
        if not auth.same((parsed.get('csrf') or [''])[0], user['csrf']):
            raise data.Forbidden('csrf')
        return parsed

    def one(form: dict, key: str, default: str = '') -> str:
        return (form.get(key) or [default])[0]

    def admin_of(request: Request, aconn: sqlite3.Connection) -> dict:
        user = user_of(request, aconn)
        if user['system_role'] != 'ADMIN':
            control.audit(aconn, user, 'ADMIN_ACCESS_DENIED', target=request.url.path, result='DENIED')
            raise data.Forbidden('admin')
        return user

    def page(request: Request, name: str, ctx: dict, status: int = 200):
        return render(request, name, ctx, status)

    # --- diagnostics / administrator dashboard ---

    @app.get('/admin')
    def admin_home(request: Request):
        with dbs() as (dconn, aconn):
            user = admin_of(request, aconn)
            now = cfg.clock()
            today, stamp = reports.warsaw(now).date(), reports.utc_text(now)
            projects = control.projects(aconn)
            sources = []
            for p in projects:
                for s in p['sources']:
                    status = ({'status': 'ARCHIVED', 'last_valid_as_of': None, 'error_code': None} if p['status'] == 'ARCHIVED'
                              else reports.source_status(dconn, p['project_id'], connect.engine_id(s), today, 0, stamp))
                    sources.append({**s, 'project_status': p['status'], **{k: status[k] for k in ('status', 'last_valid_as_of', 'error_code')}})
            failures = [dict(zip(('project_id', 'source_id', 'checked_at', 'error_code'), r)) for r in dconn.execute(
                "SELECT project_id, source_id, checked_at, error_code FROM source_checks WHERE outcome = 'FAILED' "
                'ORDER BY id DESC LIMIT 15')]
            accounts = control.users(aconn)
            ctx = {'active': 'admin', 'projects': projects, 'sources': sources, 'failures': failures,
                   'accounts': {'total': len(accounts), 'active': sum(a['active'] for a in accounts),
                                'admins': sum(a['active'] and a['system_role'] == 'ADMIN' for a in accounts),
                                'must_change': sum(a['must_change_password'] for a in accounts)},
                   'services': {'version': APP_VERSION, 'python': platform.python_version(), 'sqlite': sqlite3.sqlite_version,
                                'data_schema': dconn.execute('PRAGMA user_version').fetchone()[0],
                                'control_schema': aconn.execute('PRAGMA user_version').fetchone()[0],
                                'bind': cfg.bind_host, 'demo': cfg.demo},
                   'audit': control.audit_entries(aconn, limit=10), 'org': control.organization(aconn),
                   'pending_requests': user.get('pending_access_requests', 0), 'emergency': control.emergency_grants(aconn),
                   'to_review': control.grants_to_review(aconn), 'message': request.query_params.get('message', '')[:200],
                   'error': request.query_params.get('error', '')[:200], 'onboarding': first_steps(aconn, projects),
                   'upgrade': ops.upgrade_status(ops.Layout(cfg.home), cfg.install_dir or ops.install_dir()) if cfg.home else {}}
        return page(request, 'admin.html', ctx)

    def first_steps(aconn, projects) -> dict | None:
        """Sprint 10 / ETAP D: what is still missing after the first run, in plain language (counts only, no project content).
        Shown until there is a project and a second, independent administrator (ENFORCED)."""
        active = [p for p in projects if p['status'] != 'ARCHIVED']
        mode = control.duty_mode(aconn)
        if active and mode == 'ENFORCED':
            return None
        backups = 0
        if cfg.home:
            from .. import ops
            backups = len(ops.backups(ops.Layout(cfg.home)))
        return {'departments': len(control.departments(aconn, active_only=True)), 'backups': backups, 'projects': len(active),
                'mode': mode, 'local': bool(cfg.home) and not cfg.demo}

    @app.post('/admin/emergency/{grant_id}/review')
    async def emergency_review(request: Request, grant_id: int):
        """Sprint 10: the review after the fact of an ended break-glass grant (audited, never by its user)."""
        with dbs() as (_, aconn):
            actor = admin_of(request, aconn)
            form = await read_form(request, actor)
            try:
                control.review_emergency(aconn, actor, grant_id, one(form, 'note'))
            except control.ControlError as exc:
                return RedirectResponse('/admin?error=' + quote(str(exc)), status_code=303)
        return RedirectResponse('/admin?message=' + quote('Zapisano przegląd dostępu awaryjnego.'), status_code=303)

    # --- organisation & departments ---

    def org_page(request, aconn, message='', error=''):
        return page(request, 'admin_org.html', {'active': 'admin-org', 'org': control.organization(aconn),
                                                'departments': control.departments(aconn), 'roles': ROLES,
                                                'message': message, 'error': error}, 400 if error else 200)

    @app.get('/admin/organization')
    def admin_org(request: Request):
        with dbs() as (_, aconn):
            admin_of(request, aconn)
            return org_page(request, aconn)

    @app.post('/admin/organization')
    async def admin_org_post(request: Request):
        with dbs() as (_, aconn):
            user = admin_of(request, aconn)
            form = await read_form(request, user)
            try:
                action = one(form, 'action')
                if action == 'rename':
                    control.rename_organization(aconn, user, one(form, 'name'))
                    message = 'Zapisano nazwę organizacji.'
                else:
                    dept_id = one(form, 'department_id')
                    control.save_department(aconn, user, one(form, 'name'), one(form, 'role'), one(form, 'active', '1') == '1',
                                            int(dept_id) if dept_id.isdigit() else None)
                    message = 'Zapisano dział.'
                return org_page(request, aconn, message=message)
            except control.ControlError as exc:
                return org_page(request, aconn, error=str(exc))

    # --- users ---

    def users_page(request, aconn, **extra):
        return page(request, 'admin_users.html', {'active': 'admin-users', 'users': control.users(aconn),
                                                  'departments': control.departments(aconn, active_only=True), **extra},
                    400 if extra.get('error') else 200)

    # --- A01: requests for privileged changes, approved by a second, independent administrator ---

    def requests_page(request: Request, aconn, **extra):
        return page(request, 'admin_access_requests.html', {'active': 'admin-access', 'mode': control.duty_mode(aconn),
                                                            'pending': control.access_requests(aconn, 'PENDING'), **extra},
                    400 if extra.get('error') else 200)

    @app.get('/admin/access-requests')
    def admin_access_requests(request: Request):
        with dbs() as (_, aconn):
            admin_of(request, aconn)
            return requests_page(request, aconn)

    @app.post('/admin/access-requests/{request_id}')
    async def admin_access_request_decide(request: Request, request_id: int):
        with dbs() as (_, aconn):
            actor = admin_of(request, aconn)
            form = await read_form(request, actor)
            action = one(form, 'action')
            try:
                result = control.decide_request(aconn, actor, request_id, action == 'approve', one(form, 'reason'))
            except control.ControlError as exc:
                return requests_page(request, aconn, error=str(exc))
            message = 'Wniosek wygasł.' if result.get('expired') else 'Wniosek zatwierdzony.' if action == 'approve' else 'Wniosek odrzucony.'
            return requests_page(request, aconn, message=message, temporary=result.get('temporary'))

    @app.get('/admin/users')
    def admin_users(request: Request):
        with dbs() as (_, aconn):
            admin_of(request, aconn)
            return users_page(request, aconn)

    @app.post('/admin/users')
    async def admin_users_post(request: Request):
        with dbs() as (_, aconn):
            user = admin_of(request, aconn)
            form = await read_form(request, user)
            dept = one(form, 'department_id')
            try:
                _, password = control.create_user(aconn, user, one(form, 'username'), one(form, 'display_name'),
                                                  one(form, 'system_role', 'USER'), int(dept) if dept.isdigit() else None)
            except control.ControlError as exc:
                return users_page(request, aconn, error=str(exc), values={k: one(form, k) for k in ('username', 'display_name')})
            return users_page(request, aconn, created=one(form, 'username').strip().lower(), temporary=password)

    def user_page(request, aconn, user_id, **extra):
        return page(request, 'admin_user.html', {'active': 'admin-users', 'account': control.user(aconn, user_id),
                                                 'departments': control.departments(aconn, active_only=True), 'roles': ROLES,
                                                 'projects': control.projects(aconn, include_archived=False),
                                                 'operator_of': [o['project_id'] for o in control.source_operators(aconn, user_id)],
                                                 'triage': aconn.execute("SELECT 1 FROM user_permissions WHERE user_id = ? AND permission = 'MAIL_TRIAGE'",
                                                                         (user_id,)).fetchone() is not None,
                                                 'ai_external': aconn.execute("SELECT 1 FROM user_permissions WHERE user_id = ? AND permission = "
                                                                              "'AI_EXTERNAL'", (user_id,)).fetchone() is not None, **extra},
                    400 if extra.get('error') else 200)

    @app.get('/admin/users/{user_id}')
    def admin_user(request: Request, user_id: int):
        with dbs() as (_, aconn):
            admin_of(request, aconn)
            return user_page(request, aconn, user_id)

    @app.post('/admin/users/{user_id}')
    async def admin_user_post(request: Request, user_id: int):
        with dbs() as (_, aconn):
            actor = admin_of(request, aconn)
            form = await read_form(request, actor)
            action, extra = one(form, 'action'), {}
            try:
                if action == 'update':
                    dept = one(form, 'department_id')
                    control.update_user(aconn, actor, user_id, one(form, 'display_name'), one(form, 'system_role'),
                                        int(dept) if dept.isdigit() else None)
                    extra['message'] = 'Zapisano dane konta.'
                elif action in ('activate', 'deactivate'):
                    control.set_active(aconn, actor, user_id, action == 'activate')
                    extra['message'] = 'Konto aktywowane.' if action == 'activate' else 'Konto dezaktywowane, sesje zakończone.'
                elif action in ('grant', 'revoke'):
                    control.set_project_role(aconn, actor, user_id, one(form, 'project_id'),
                                             one(form, 'role') if action == 'grant' else None)
                    extra['message'] = 'Zmieniono dostęp do projektu (obowiązuje także w otwartych sesjach).'
                elif action in ('operator_on', 'operator_off'):  # PF-002: data operator of one project
                    control.set_source_operator(aconn, actor, user_id, one(form, 'project_id'), action == 'operator_on', cfg.security_clock())
                    extra['message'] = 'Zmieniono wyznaczenie operatora danych (dostęp do treści źródeł w kreatorze importu).'
                elif action == 'reset':
                    extra['temporary'] = control.reset_password(aconn, actor, user_id)
                elif action in ('triage_on', 'triage_off'):
                    from .. import mailcenter
                    mailcenter.set_triage(aconn, actor, user_id, action == 'triage_on', cfg.security_clock())
                    extra['message'] = 'Zmieniono uprawnienie MAIL_TRIAGE.'
                elif action in ('ai_external_on', 'ai_external_off'):
                    from ..ai import policy as ai_policy
                    ai_policy.set_permission(aconn, actor, user_id, 'AI_EXTERNAL', action == 'ai_external_on', cfg.security_clock())
                    extra['message'] = 'Zmieniono uprawnienie AI_EXTERNAL (przekazywanie danych zewnętrznym dostawcom AI).'
                elif action == 'sessions':
                    extra['message'] = f'Zakończono sesje: {control.invalidate_sessions(aconn, actor, user_id)}.'
                else:
                    raise control.ControlError('Nieznana operacja.')
            except control.ControlError as exc:
                extra = {'error': str(exc)}
            return user_page(request, aconn, user_id, **extra)

    # --- projects ---

    @app.get('/admin/projects')
    def admin_projects(request: Request):
        with dbs() as (_, aconn):
            admin_of(request, aconn)
            from .. import project_templates
            actor = user_of(request, aconn)
            return page(request, 'admin_projects.html', {'active': 'admin-projects', 'projects': control.projects(aconn),
                                                         'drafts': project_templates.drafts(aconn, actor)})

    def wizard(request, aconn, values=None, error=''):
        return page(request, 'admin_project_new.html', {'active': 'admin-projects', 'values': values or {},
                                                        'departments': control.departments(aconn, active_only=True),
                                                        'managers': [u for u in control.users(aconn) if u['active']],
                                                        'statuses': [s for s in control.STATUSES if s != 'ARCHIVED'], 'error': error},
                    400 if error else 200)

    @app.get('/admin/projects/new')
    def admin_project_new(request: Request):
        with dbs() as (_, aconn):
            admin_of(request, aconn)
            return wizard(request, aconn)

    @app.post('/admin/projects')
    async def admin_project_create(request: Request):
        with dbs() as (_, aconn):
            actor = admin_of(request, aconn)
            form = await read_form(request, actor)
            values = {k: one(form, k) for k in ('project_id', 'name', 'description', 'customer', 'manager_user_id',
                                                'planned_start', 'planned_end', 'status', 'source_path')}
            values['departments'] = form.get('departments', [])
            try:
                pid = control.create_project(aconn, actor, cfg.root, values)
            except control.ControlError as exc:
                return wizard(request, aconn, values, str(exc))
        return RedirectResponse(f'/admin/projects/{quote(pid)}', status_code=303)

    def project_page(request, aconn, pid, **extra):
        project = next((p for p in control.projects(aconn) if p['project_id'] == pid), None)
        if project is None:
            raise control.ControlError('Nie znaleziono projektu.')
        members = [u for u in control.users(aconn) if pid in u['projects']]
        from ..ai import policy as ai_policy
        return page(request, 'admin_project.html', {'active': 'admin-projects', 'project': project, 'members': members,
                                                    'transitions': control.TRANSITIONS[project['status']],
                                                    'ai_policy': ai_policy.project_policy(aconn, pid), 'ai_levels': ai_policy.LEVELS, **extra},
                    400 if extra.get('error') else 200)

    @app.get('/admin/projects/{pid}')
    def admin_project(request: Request, pid: str, created: str = '', note: str = ''):
        with dbs() as (_, aconn):
            admin_of(request, aconn)
            if created:  # Sprint 09: after the wizard
                return project_page(request, aconn, pid, message=('Utworzono projekt. ' + note[:400]).strip())
            return project_page(request, aconn, pid)

    @app.post('/admin/projects/{pid}/ai-policy')
    async def admin_project_ai_policy(request: Request, pid: str):
        """L03: which information classes may reach external / local language models for this project (default: none external)."""
        from ..ai import policy as ai_policy
        with dbs() as (_, aconn):
            actor = admin_of(request, aconn)
            form = await read_form(request, actor)
            try:
                ai_policy.set_project_policy(aconn, actor, pid, one(form, 'external'), one(form, 'local'), cfg.security_clock())
                return project_page(request, aconn, pid, message='Zmieniono politykę danych AI projektu.')
            except (ValueError, control.ControlError) as exc:
                return project_page(request, aconn, pid, error=str(exc))

    @app.post('/admin/projects/{pid}/status')
    async def admin_project_status(request: Request, pid: str):
        with dbs() as (_, aconn):
            actor = admin_of(request, aconn)
            form = await read_form(request, actor)
            try:
                control.set_project_status(aconn, actor, pid, one(form, 'status'))
                return project_page(request, aconn, pid, message='Zmieniono status projektu.')
            except control.ControlError as exc:
                return project_page(request, aconn, pid, error=str(exc))

    # --- audit ---

    @app.get('/admin/audit')
    def admin_audit(request: Request, project: str = '', actor: str = '', action: str = '', since: str = '', until: str = '', number: str = Query('1', alias='page')):
        size, number = 50, max(1, min(int(number), 100_000)) if number.isdigit() else 1  # Sprint 12 (A-05): pages instead of one list of 500 rows
        with dbs() as (_, aconn):
            admin_of(request, aconn)
            filters = {'project_id': project[:32], 'actor': actor[:40], 'action': action[:60], 'since': since[:20], 'until': until[:20]}
            entries = control.audit_entries(aconn, **filters, limit=size + 1, offset=(number - 1) * size)
            actions = [a for (a,) in aconn.execute('SELECT DISTINCT action FROM audit_log ORDER BY action')]
        from urllib.parse import urlencode
        query = {'project': filters['project_id'], **{k: filters[k] for k in ('actor', 'action', 'since', 'until')}}
        link = lambda n: '/admin/audit?' + urlencode({**{k: v for k, v in query.items() if v}, 'page': n})
        return page(request, 'audit.html', {'active': 'admin-audit', 'entries': entries[:size], 'filters': filters, 'actions': actions, 'number': number,
                                            'prev': link(number - 1) if number > 1 else '', 'next': link(number + 1) if len(entries) > size else ''})

    # --- organisation dashboard (managers, only their projects) ---

    @app.get('/organization')
    def organization(request: Request):
        with dbs() as (dconn, aconn):
            user = user_of(request, aconn)
            managed = [pid for pid, role in user['projects'].items() if role == 'PROJECT_MANAGER']
            if not managed:
                raise data.Forbidden('organization')
            rows, now = [], cfg.clock()
            for pid in managed:
                access = data.access_for(user, pid, cfg.root)
                src, state = data.snapshot(dconn, access, now)
                row = {'project_id': pid, 'source': src, 'available': state is not None}
                if state is not None:
                    s = reports.build(dconn, cfg.root, pid, 'daily', now)['sections']
                    row.update(overdue=len(s['overdue']), at_risk=len(s['at_risk_dependencies']) + len(s['blocked']),
                               handoffs=len(s['unconfirmed_handoffs']), shortages=len(s['material_shortages']),
                               decisions=len(s['decisions_required']))
                rows.append(row)
            meta = {p['project_id']: p for p in control.projects(aconn)}
        available = [r for r in rows if r['available']]
        totals = {k: sum(r[k] for r in available) for k in ('overdue', 'at_risk', 'handoffs', 'shortages', 'decisions')}
        return page(request, 'org_dashboard.html', {'active': 'organization', 'rows': rows, 'meta': meta, 'totals': totals,
                                                    'complete': len(available) == len(rows),
                                                    'active_projects': sum(1 for r in rows if meta.get(r['project_id'], {}).get('status', 'ACTIVE') == 'ACTIVE')})

    from .connect_views import install as install_connect
    install_connect(app, cfg, dbs, user_of, render, read_form, one, admin_of)
    from .automate_views import install as install_automate
    install_automate(app, cfg, dbs, user_of, render, read_form, one, admin_of)
    from .approvals_views import install as install_approvals
    install_approvals(app, cfg, dbs, user_of, render, read_form, one)
    from .copilot_views import install as install_copilot
    install_copilot(app, cfg, dbs, user_of, render, read_form, one, admin_of)
    from .mail_views import install as install_mail
    install_mail(app, cfg, dbs, user_of, render, read_form, one)
    @app.get('/admin/integrations')
    def integration_center(request: Request):
        """ETAP G: one honest overview of every integration; states come from the owning modules, never inferred."""
        from .. import integrations
        with dbs() as (dconn, aconn):
            actor = admin_of(request, aconn)
            sections = integrations.overview(aconn, dconn, cfg, cfg.clock(), actor)
        return page(request, 'admin_integrations.html', {'active': 'admin-integrations', 'sections': sections, 'mode': cfg.mode})

    from .ops_views import install as install_ops
    install_ops(app, cfg, dbs, user_of, render, read_form, one, admin_of)
    from .scheduler_views import install as install_scheduler
    install_scheduler(app, cfg, dbs, user_of, render, read_form, one, admin_of)

    # --- own password ---

    @app.get('/account/password')
    def password_form(request: Request):
        with dbs() as (_, aconn):
            user = user_of(request, aconn)
        return page(request, 'password.html', {'active': 'settings', 'forced': user['must_change_password']})

    @app.post('/account/password')
    async def password_change(request: Request):
        with dbs() as (_, aconn):
            user = user_of(request, aconn)
            form = await read_form(request, user)
            if one(form, 'new') != one(form, 'confirm'):
                return page(request, 'password.html', {'forced': user['must_change_password'], 'error': 'Hasła nie są zgodne.'}, 400)
            try:
                control.change_own_password(aconn, user, one(form, 'current'), one(form, 'new'), request.cookies.get('pf_session'))
            except control.ControlError as exc:
                return page(request, 'password.html', {'forced': user['must_change_password'], 'error': str(exc)}, 400)
        return RedirectResponse('/', status_code=303)
