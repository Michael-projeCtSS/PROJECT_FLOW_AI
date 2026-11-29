"""Mail Center Preview web views (synthetic messages; nothing is ever sent)."""
from __future__ import annotations

from urllib.parse import quote

from fastapi import Request
from fastapi.responses import RedirectResponse

from .. import approvals, mailcenter
from . import data


def install(app, cfg, dbs, user_of, render, read_form, one) -> None:
    def page(request, aconn, user, key, message='', error=''):
        try:
            m = mailcenter.message(aconn, user, key)
        except PermissionError as exc:
            raise data.Forbidden('mail') from exc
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
