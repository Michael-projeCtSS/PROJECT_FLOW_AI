"""Operations views (Sprint 08 / ETAP F): first-run wizard (LOCAL/TEST mode) and the operations page for administrators."""
from __future__ import annotations

import secrets
from urllib.parse import parse_qs, quote

from fastapi import Depends, Request
from fastapi.responses import RedirectResponse

from .. import ops
from . import data, forms

SETUP_ATTEMPTS = 5


def install(app, cfg, dbs, user_of, render, read_form, one, admin_of) -> None:
    state = {'failures': 0, 'done': cfg.setup_token is None}

    def needed() -> bool:
        if state['done']:
            return False
        with dbs() as (_, aconn):
            if not ops.setup_needed(aconn):
                state['done'] = True
        return not state['done']

    @app.middleware('http')
    async def first_run(request: Request, call_next):
        """While no administrator exists in LOCAL/TEST mode, every page leads to the first-run wizard."""
        # Sprint 10: the launcher's readiness and stop endpoints work before the first administrator exists
        if cfg.setup_token and not request.url.path.startswith(('/setup', '/static/', '/healthz', '/__ops/')) and needed():
            return RedirectResponse('/setup', status_code=303)
        return await call_next(request)

    def setup_page(request, error='', status=200):
        return render(request, 'setup.html', {'error': error, 'mode': cfg.mode, 'home': str(cfg.home or '')}, status)

    @app.get('/setup')
    def setup(request: Request):
        if not cfg.setup_token or not needed():
            raise data.Forbidden('setup')  # closed for good once an administrator exists
        return setup_page(request)

    @app.post('/setup')
    async def setup_submit(request: Request):
        if not cfg.setup_token or not needed():
            raise data.Forbidden('setup')
        if state['failures'] >= SETUP_ATTEMPTS:
            return setup_page(request, 'Zbyt wiele błędnych prób — uruchom aplikację ponownie, aby otrzymać nowy kod.', 429)
        form = {k: v[0] for k, v in parse_qs((await request.body())[:cfg.max_body].decode('utf-8', 'replace'), keep_blank_values=True).items()}
        if not secrets.compare_digest(form.get('token', ''), cfg.setup_token):
            state['failures'] += 1
            return setup_page(request, 'Nieprawidłowy kod pierwszego uruchomienia (wypisany w oknie konsoli przy starcie).', 403)
        try:
            with dbs() as (_, aconn):
                ops.create_first_admin(aconn, form.get('organization', ''), form.get('username', ''), form.get('display_name', ''),
                                       form.get('password', ''), form.get('confirm', ''))
        except (ops.OpsError, ValueError) as exc:
            return setup_page(request, str(exc), 400)
        state['done'] = True
        return RedirectResponse('/login', status_code=303)

    def ops_page(request, message='', error=''):
        lay = ops.Layout(cfg.home) if cfg.home else None
        return render(request, 'admin_operations.html', {
            'active': 'admin-operations', 'mode': cfg.mode, 'home': str(cfg.home or ''), 'diag': ops.diagnostics(lay) if lay else None,
            'backups': ops.backups(lay) if lay else [], 'message': message[:300], 'error': error[:300]}, 400 if error else 200)

    @app.get('/admin/operations')
    def admin_operations(request: Request, message: str = '', error: str = ''):
        with dbs() as (_, aconn):
            admin_of(request, aconn)
        return ops_page(request, message, error)

    @app.post('/admin/operations/backup')
    def admin_backup(request: Request, body: bytes = Depends(forms.body_of)):
        """Deliberate consistent backup (administrator, CSRF, audited). Restore is a CLI step with the application stopped."""
        if not cfg.home:
            raise data.Forbidden('backup')  # the demo session has nothing worth keeping
        with dbs() as (_, aconn):
            actor = admin_of(request, aconn)
            forms.parse_form(body, actor)
        try:
            path = ops.backup(ops.Layout(cfg.home), 'MANUAL')
        except (ops.OpsError, OSError) as exc:
            return RedirectResponse('/admin/operations?error=' + quote(str(exc)), status_code=303)
        from .. import control
        with dbs() as (_, aconn):
            control.audit(aconn, actor, 'BACKUP_CREATED', target=path.name)
        return RedirectResponse('/admin/operations?message=' + quote(f'Utworzono kopię zapasową {path.name}.'), status_code=303)
