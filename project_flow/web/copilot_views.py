"""Copilot web views: project assistant tab, dashboard panel target, client-reply proposal, AI configuration (admin)."""
from __future__ import annotations

from urllib.parse import quote

from fastapi import Depends, Request
from fastapi.responses import RedirectResponse

from .. import approvals, control, copilot
from ..ai import contract as ai_contract
from ..ai import service as ai_service
from . import data, forms

REMINDER_LABELS = {'TASK_DUE_SOON': 'Zbliża się termin', 'TASK_OVERDUE': 'Po terminie', 'TASK_ESCALATION': 'Eskalacja: zadanie po terminie',
                   'HANDOFF_WAITING': 'Przekazanie po terminie', 'HANDOFF_ESCALATION': 'Eskalacja: przekazanie',
                   'APPROVAL_PENDING': 'Sprawa czeka na decyzję', 'APPROVAL_ESCALATION': 'Eskalacja: sprawa bez decyzji'}


def install(app, cfg, dbs, user_of, render, read_form, one, admin_of) -> None:
    def project_user(request, aconn, pid):
        user = user_of(request, aconn)
        access = data.access_for(user, pid, cfg.root)  # backend ACL (403 without the project role)
        return user, access

    @app.get('/p/{pid}/assistant')
    def assistant(request: Request, pid: str, error: str = '', q: str = ''):
        with dbs() as (dconn, aconn):
            user, access = project_user(request, aconn, pid)
            ctx = copilot.build_context(aconn, dconn, user, pid, cfg.clock())
            provider = copilot.PROVIDERS.get(copilot.settings(aconn)['provider'], copilot.PROVIDERS['deterministic'])
            ai_state = ai_service.state(aconn)
            return render(request, 'assistant.html', {
                'access': access, 'active': 'assistant', 'history': copilot.history(aconn, dconn, user, pid, cfg.clock()),
                'suggested': copilot.SUGGESTED, 'retention': copilot.settings(aconn).get('history_retention_days', 30),
                'provider': provider, 'ai_state': ai_state, 'completeness': ctx.completeness,
                'sources': ctx.sources, 'error': error[:200], 'q': q[:500], 'source': data.snapshot(dconn, access, cfg.clock())[0]})

    @app.post('/p/{pid}/assistant')
    def assistant_ask(request: Request, pid: str, body: bytes = Depends(forms.body_of)):
        with dbs() as (dconn, aconn):
            user, _ = project_user(request, aconn, pid)
            form = forms.parse_form(body, user)
            question = one(form, 'question').strip()
            if question:
                try:
                    copilot.ask(aconn, dconn, user, pid, question, cfg.clock())
                except ValueError:  # the answer failed validation: refused, never shown — and never an HTTP 500
                    return RedirectResponse(f'/p/{quote(pid)}/assistant?error=' + quote('Odpowiedź odrzucona przez walidację dowodów — '
                                            'zadaj pytanie inaczej.'), status_code=303)
        return RedirectResponse(f'/p/{quote(pid)}/assistant#last', status_code=303)

    @app.post('/p/{pid}/assistant/scope')
    async def assistant_scope(request: Request, pid: str):
        """L03: preview of what would reach the model for this question — field names only, for the asking user only."""
        with dbs() as (dconn, aconn):
            user, access = project_user(request, aconn, pid)
            form = await read_form(request, user)
            question = one(form, 'question').strip()[:500]
            scope = copilot.llm_scope(aconn, dconn, user, pid, question, cfg.clock())
            return render(request, 'assistant_scope.html', {'access': access, 'active': 'assistant', 'scope': scope, 'question': question})

    @app.post('/p/{pid}/assistant/clear')
    async def assistant_clear(request: Request, pid: str):
        with dbs() as (_, aconn):
            user, _ = project_user(request, aconn, pid)
            await read_form(request, user)
            copilot.clear_history(aconn, user, pid)
        return RedirectResponse(f'/p/{quote(pid)}/assistant', status_code=303)

    @app.post('/p/{pid}/assistant/reply-case')
    async def assistant_reply_case(request: Request, pid: str):
        with dbs() as (dconn, aconn):
            user, access = project_user(request, aconn, pid)
            form = await read_form(request, user)
            if not access.is_pm:
                raise data.Forbidden('client-reply')
            try:
                key = copilot.create_client_reply_case(aconn, dconn, user, pid, 'en' if one(form, 'lang') == 'en' else 'pl', cfg.clock())
            except approvals.ApprovalError as exc:
                return RedirectResponse(f'/p/{quote(pid)}/assistant?error={quote(str(exc)[:200])}', status_code=303)
        return RedirectResponse(f'/approvals/{key}', status_code=303)

    @app.get('/p/{pid}/reminders')
    def reminders_view(request: Request, pid: str):
        from .. import reminders
        with dbs() as (dconn, aconn):
            user, access = project_user(request, aconn, pid)
            return render(request, 'reminders.html', {'access': access, 'active': 'reminders', 'items': reminders.for_role(dconn, pid, access.role),
                                                      'kinds': REMINDER_LABELS, 'source': data.snapshot(dconn, access, cfg.clock())[0]})

    @app.post('/p/{pid}/reminders/mute')
    async def reminders_mute(request: Request, pid: str):
        from .. import reminders
        with dbs() as (_, aconn):
            user, _ = project_user(request, aconn, pid)
            form = await read_form(request, user)
            hours = one(form, 'hours', '24')
            try:
                reminders.mute(aconn, user, pid, one(form, 'entity_kind')[:40], one(form, 'entity_key'), int(hours) if hours.isdigit() else 0,
                               cfg.clock())
            except reminders.ReminderError as exc:
                raise control.ControlError(str(exc)) from exc
        return RedirectResponse(f'/p/{quote(pid)}/reminders', status_code=303)

    @app.get('/admin/ai')
    def ai_settings(request: Request, error: str = '', saved: str = '', tested: str = ''):
        with dbs() as (_, aconn):
            admin_of(request, aconn)
            now = cfg.security_clock()
            return render(request, 'admin_ai.html', {
                'active': 'admin-ai', 'settings': copilot.settings(aconn), 'providers': {n: p for n, p in copilot.PROVIDERS.items()
                                                                                          if n != copilot.FALLBACK},
                'info': ai_contract.PROVIDERS, 'state': ai_service.state(aconn), 'usage': ai_service.usage(aconn, now),
                'errors': ai_service.errors(aconn), 'error_labels': ai_contract.ERRORS, 'default_model': ai_contract.DEFAULT_MODEL,
                'error': error[:200], 'saved': bool(saved), 'tested': bool(tested)})

    @app.post('/admin/ai')
    async def ai_settings_save(request: Request):
        with dbs() as (_, aconn):
            actor = admin_of(request, aconn)
            form = await read_form(request, actor)
            keys = ('provider', 'model', 'endpoint', 'timeout_s', 'context_limit', 'monthly_budget', 'max_context_tokens', 'max_output_tokens',
                    'max_retries', 'user_calls_per_hour', 'global_calls_per_hour', 'price_input_per_mtok', 'price_output_per_mtok', 'cost_currency',
                    'monthly_cost_limit')
            try:
                copilot.save_settings(aconn, actor, {**{k: one(form, k) for k in keys}, 'external_enabled': one(form, 'external_enabled') or '0'},
                                      cfg.security_clock())
            except ValueError as exc:
                return RedirectResponse(f'/admin/ai?error={quote(str(exc)[:200])}', status_code=303)
        return RedirectResponse('/admin/ai?saved=1', status_code=303)

    @app.post('/admin/ai/test')
    def ai_settings_test(request: Request, body: bytes = Depends(forms.body_of)):
        """Deliberate connection test (administrator, CSRF, audited): key + model lookup, no tokens generated."""
        with dbs() as (_, aconn):
            actor = admin_of(request, aconn)
            forms.parse_form(body, actor)
            try:
                ai_service.test_connection(aconn, actor, cfg.security_clock())
            except ai_contract.AIError as exc:
                return RedirectResponse(f'/admin/ai?error={quote(exc.message[:200])}', status_code=303)
        return RedirectResponse('/admin/ai?tested=1', status_code=303)
