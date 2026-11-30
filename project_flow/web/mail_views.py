"""Mail Center Preview web views (synthetic messages; nothing is ever sent)."""
from __future__ import annotations

from urllib.parse import quote

from fastapi import Depends, Request
from fastapi.responses import RedirectResponse

from .. import approvals, control, mailcenter, source_io
from . import data, forms


def install(app, cfg, dbs, user_of, render, read_form, one) -> None:
    def admin(request, aconn):
        user = user_of(request, aconn)
        if user.get('system_role') != 'ADMIN':
            raise data.Forbidden('admin-mail')  # the same 403 as every other administration page
        return user

    def page(request, aconn, user, key, message='', error=''):
        try:
            m = mailcenter.message(aconn, user, key)
        except PermissionError as exc:
            raise data.Forbidden('mail') from exc
        m['thread'] = mailcenter.thread(aconn, user, m)
        return render(request, 'mail_message.html', {'active': 'mail', 'm': m, 'classes': mailcenter.CLASSES, 'message': message,
                                                     'error': error,
                                                     'managed': sorted(mailcenter._senders(aconn)) if mailcenter.can_triage(aconn, user)
                                                     else sorted(mailcenter._managed(aconn, user)),
                                                     'states': approvals.STATES}, 400 if error else 200)

    @app.get('/mail-center')
    def mail_center(request: Request, tab: str = 'inbox'):
        with dbs() as (_, aconn):
            user = user_of(request, aconn)
            if not mailcenter.can_open_center(aconn, user):
                raise data.Forbidden('mail')
            tab = tab if tab in dict(mailcenter.TABS) else 'inbox'
            return render(request, 'mail_center.html', {'active': 'mail', 'tab': tab, 'tabs': mailcenter.TABS, 'demo': cfg.demo,
                                                        'rows': mailcenter.listing(aconn, user, tab), 'classes': mailcenter.CLASSES,
                                                        'states': approvals.STATES})

    @app.post('/mail-center/load-demo')
    async def mail_load(request: Request):
        with dbs() as (_, aconn):
            user = user_of(request, aconn)
            await read_form(request, user)
            if not cfg.demo or not mailcenter.can_open_center(aconn, user):
                raise data.Forbidden('mail')
            mailcenter.load_synthetic(aconn, cfg.clock())
        return RedirectResponse('/mail-center', status_code=303)

    @app.get('/mail-center/{key}')
    def mail_message(request: Request, key: str):
        with dbs() as (_, aconn):
            return page(request, aconn, user_of(request, aconn), key[:60])

    @app.post('/mail-center/{key}/assign')
    async def mail_assign(request: Request, key: str):
        with dbs() as (_, aconn):
            user = user_of(request, aconn)
            form = await read_form(request, user)
            try:
                mailcenter.assign(aconn, user, key[:60], one(form, 'project_id'), cfg.clock())
                return page(request, aconn, user, key[:60], message='Przypisano wiadomość do projektu.')
            except mailcenter.MailError as exc:
                return page(request, aconn, user, key[:60], error=str(exc))

    @app.post('/mail-center/{key}/verify-identity')
    async def mail_verify_identity(request: Request, key: str):
        with dbs() as (_, aconn):
            user = user_of(request, aconn)
            form = await read_form(request, user)
            try:
                mailcenter.confirm_sender(aconn, user, key[:60], one(form, 'note'), cfg.clock())
                return page(request, aconn, user, key[:60], message='Potwierdzono tożsamość nadawcy (zapisano w audycie).')
            except mailcenter.MailError as exc:
                return page(request, aconn, user, key[:60], error=str(exc))

    @app.post('/mail-center/{key}/summarize')
    def mail_summarize(request: Request, key: str, body: bytes = Depends(forms.body_of)):
        with dbs() as (_, aconn):
            user = user_of(request, aconn)
            forms.parse_form(body, user)
            try:
                result = mailcenter.summarize(aconn, user, key[:60], cfg.clock())
                return page(request, aconn, user, key[:60], message=result['label'])
            except mailcenter.MailError as exc:
                return page(request, aconn, user, key[:60], error=str(exc))

    @app.get('/admin/mail')
    def admin_mail(request: Request, message: str = '', error: str = ''):
        with dbs() as (_, aconn):
            user = admin(request, aconn)
            return render(request, 'admin_mail.html', {'active': 'admin-mail', 's': mailcenter.settings(aconn),
                                                       'graph_state': source_io.graph_state(aconn), 'message': message[:200], 'error': error[:200]})

    @app.post('/admin/mail')
    async def admin_mail_save(request: Request):
        with dbs() as (_, aconn):
            user = admin(request, aconn)
            form = await read_form(request, user)
            try:
                mailcenter.save_settings(aconn, user, {k: one(form, k) for k in ('provider', 'mailbox', 'enabled', 'retention_days', 'trusted_authserv_id')}, cfg.security_clock())
            except mailcenter.MailError as exc:
                return RedirectResponse(f'/admin/mail?error={quote(str(exc))}', status_code=303)
        return RedirectResponse('/admin/mail?message=' + quote('Zapisano ustawienia poczty.'), status_code=303)

    @app.post('/admin/mail/sync')
    def admin_mail_sync(request: Request, body: bytes = Depends(forms.body_of)):
        """Deliberate read-only sync now (administrator, CSRF, audited) — never sends anything."""
        with dbs() as (_, aconn):
            user = admin(request, aconn)
            forms.parse_form(body, user)
            try:
                r = mailcenter.sync(aconn, cfg.clock())
            except mailcenter.MailError as exc:
                return RedirectResponse(f'/admin/mail?error={quote(str(exc))}', status_code=303)
            control.audit(aconn, user, 'MAIL_SYNC_RUN', new=r)
        text = f"Synchronizacja: {r['outcome']}" + (f" — nowe {r['new']}, duplikaty {r['duplicates']}" if r['outcome'] == 'OK' else f" ({r.get('code')})")
        return RedirectResponse('/admin/mail?message=' + quote(text), status_code=303)

    @app.post('/mail-center/{key}/draft')
    async def mail_draft(request: Request, key: str):
        with dbs() as (dconn, aconn):
            user = user_of(request, aconn)
            form = await read_form(request, user)
            try:
                case_key = mailcenter.draft(dconn, aconn, user, key[:60], cfg.clock())
            except (mailcenter.MailError, approvals.ApprovalError) as exc:
                return page(request, aconn, user, key[:60], error=str(exc))
        return RedirectResponse(f'/approvals/{quote(case_key)}', status_code=303)
