"""P05 approval centre: lists, details with evidence, decisions and edits. Every decision re-checks the user's current
project role on the server; a technical administrator gets no automatic right to decide. Approving sends nothing."""
from __future__ import annotations

from urllib.parse import quote

from fastapi import Request
from fastapi.responses import RedirectResponse

from .. import approvals, control
from . import data

TAB_LABELS = (('mine', 'Oczekujące na moją decyzję'), ('created', 'Utworzone przeze mnie'), ('approved', 'Zatwierdzone'),
              ('rejected', 'Odrzucone'), ('changes', 'Wymagające poprawy'), ('expired', 'Wygasłe'))


def install(app, cfg, dbs, user_of, render, read_form, one) -> None:
    def maintain(dconn, aconn, user) -> None:
        """Idempotent upkeep for the user's projects: handoff cases, expiry and invalidation, decision bridge."""
        now = cfg.clock()
        for pid in user['projects']:
            try:
                entry = approvals.project_entry(aconn, pid)
            except approvals.ApprovalError:
                continue
            approvals.sync_handoffs(aconn, dconn, entry, now)
            approvals.revalidate(aconn, dconn, now, pid)
        approvals.apply_handoff_decisions(aconn, dconn, now)

    @app.get('/approvals')
    def approval_centre(request: Request, tab: str = 'mine'):
        with dbs() as (dconn, aconn):
            user = user_of(request, aconn)
            maintain(dconn, aconn, user)
            tab = tab if tab in dict(TAB_LABELS) else 'mine'
            rows = approvals.listing(aconn, user, tab)
            counts = {t: len(approvals.listing(aconn, user, t)) for t, _ in TAB_LABELS}
        return render(request, 'approvals.html', {'active': 'approvals', 'tab': tab, 'tabs': TAB_LABELS, 'rows': rows, 'counts': counts,
                                                  'types': approvals.CASE_TYPES, 'states': approvals.STATES})

    def new_form(request, user, values=None, error=''):
        return render(request, 'approval_new.html', {'active': 'approvals', 'values': values or {}, 'error': error,
                                                     'projects': sorted(user['projects']), 'types': approvals.MANUAL_TYPES,
                                                     'labels': approvals.CASE_TYPES}, 400 if error else 200)

    @app.get('/approvals/new')
    def approval_new(request: Request):
        with dbs() as (_, aconn):
            return new_form(request, user_of(request, aconn))

    @app.post('/approvals')
    async def approval_create(request: Request):
        with dbs() as (dconn, aconn):
            user = user_of(request, aconn)
            form = await read_form(request, user)
            values = {k: one(form, k) for k in ('project_id', 'case_type', 'title', 'body', 'rationale', 'tasks')}
            try:
                key = approvals.create_manual(aconn, dconn, user, values, cfg.clock())
            except approvals.ApprovalError as exc:
                return new_form(request, user, values, str(exc))
        return RedirectResponse(f'/approvals/{quote(key)}', status_code=303)

    def detail(request, aconn, user, key: str, message: str = '', error: str = ''):
        case = approvals.details(aconn, key)
        if not approvals.can_view(aconn, user, case):
            raise data.Forbidden('approval')
        return render(request, 'approval.html', {
            'active': 'approvals', 'case': case, 'types': approvals.CASE_TYPES, 'states': approvals.STATES,
            'can_decide': approvals.can_decide(aconn, user, case) and case['state'] == 'PENDING_REVIEW',
            'can_edit': approvals.can_edit(aconn, user, case) and case['state'] in ('DRAFT', 'PENDING_REVIEW', 'CHANGES_REQUESTED', 'INVALIDATED')
                        and case['case_type'] != 'DOCUMENT_HANDOFF',
            'can_submit': approvals.can_edit(aconn, user, case) and case['state'] == 'DRAFT',
            'can_cancel': approvals.can_edit(aconn, user, case) and (case['state'], 'CANCEL') in approvals.TRANSITIONS
                          and not (case['case_type'] == 'DOCUMENT_HANDOFF' and case['state'] == 'APPROVED'),
            'message': message, 'error': error}, 400 if error else 200)

    @app.get('/approvals/{key}')
    def approval_detail(request: Request, key: str):
        with dbs() as (dconn, aconn):
            user = user_of(request, aconn)
            maintain(dconn, aconn, user)
            try:
                return detail(request, aconn, user, key[:20])
            except approvals.ApprovalError as exc:
                raise control.ControlError(str(exc)) from exc

    @app.post('/approvals/{key}/decide')
    async def approval_decide(request: Request, key: str):
        with dbs() as (dconn, aconn):
            user = user_of(request, aconn)
            form = await read_form(request, user)
            version = one(form, 'version')
            try:
                state = approvals.decide(aconn, dconn, user, key[:20], one(form, 'action'), version=int(version) if version.isdigit() else -1,
                                         binding_hash=one(form, 'binding_hash'), reason=one(form, 'reason'), now=cfg.clock())
                return detail(request, aconn, user, key[:20], message=f'Stan sprawy: {approvals.STATES[state]}.')
            except approvals.ApprovalError as exc:
                return detail(request, aconn, user, key[:20], error=str(exc))

    @app.post('/approvals/{key}/edit')
    async def approval_edit(request: Request, key: str):
        with dbs() as (dconn, aconn):
            user = user_of(request, aconn)
            form = await read_form(request, user)
            version = one(form, 'version')
            try:
                new = approvals.edit(aconn, dconn, user, key[:20], version=int(version) if version.isdigit() else -1, title=one(form, 'title'),
                                     body=one(form, 'body'), rationale=one(form, 'rationale'), now=cfg.clock())
                return detail(request, aconn, user, key[:20], message=f'Zapisano wersję v{new} jako szkic — przekaż ją do decyzji.')
            except approvals.ApprovalError as exc:
                return detail(request, aconn, user, key[:20], error=str(exc))
