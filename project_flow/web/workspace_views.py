"""Sprint 09 project views of the engineering workspace: materials, FAT/SAT, change register, data sources, and the
"reviewed" marker. Read-only over the consolidated model (sources are never written); every view is computed on the
user's ACL projection by project_flow.workspace; filters come from GET parameters only."""
from __future__ import annotations

from datetime import timedelta
from urllib.parse import quote

from fastapi import Depends, Request
from fastapi.responses import RedirectResponse

from .. import connect, control, local_tasks, reports, source_io, workspace
from . import data, forms
from .i18n import error_text


def install(app, cfg, dbs, user_of, render, project_page) -> None:
    def builder(fn):
        fn.control = True
        return fn

    @app.get('/p/{pid}/materials')
    def materials_view(request: Request, pid: str, q: str = '', status: str = '', risk: str = ''):
        @builder
        def build(d, a, c):
            ws = data.work(d, c, a, cfg.clock(), cards=False)
            rows = workspace.materials(ws)
            statuses = sorted({r.get('status') for r in rows if r.get('status')})
            needle = q.strip().casefold()[:80]
            shown = [r for r in rows if (not status or r.get('status') == status) and (not risk or r['reasons'])
                     and (not needle or needle in ' '.join(str(r.get(k, '')) for k in ('material_id', 'description', 'task_id', 'task_title')).casefold())]
            return {'source': data.source_of_ws(ws), 'rows': shown, 'total': len(rows), 'statuses': statuses,
                    'filters': {'q': q[:80], 'status': status, 'risk': risk}, 'reasons': workspace.MATERIAL_REASONS,
                    'available': ws.state != {} or bool(rows)}
        return project_page(request, pid, 'materials', build)

    @app.get('/p/{pid}/tests')
    def tests_view(request: Request, pid: str, type: str = '', device: str = '', status: str = '', q: str = ''):
        @builder
        def build(d, a, c):
            ws = data.work(d, c, a, cfg.clock())
            kind = type if type in ('FAT', 'SAT') else ''
            state = status if status in workspace.TEST_STATES else ''
            view = workspace.fat_sat(ws, kind, device[:60], q[:80], state)
            return {'source': data.source_of_ws(ws), 'view': view, 'states': workspace.TEST_STATES,
                    'filters': {'type': kind, 'device': device[:60], 'status': state, 'q': q[:80]}}
        return project_page(request, pid, 'tests', build)

    @app.get('/p/{pid}/changes')
    def changes_view(request: Request, pid: str, status: str = '', q: str = ''):
        @builder
        def build(d, a, c):
            ws = data.work(d, c, a, cfg.clock())
            view = workspace.changes(ws, status[:20], q[:80])
            return {'source': data.source_of_ws(ws), 'view': view, 'filters': {'status': status[:20], 'q': q[:80]},
                    'new_events': workspace.new_events(ws) if ws.seen_event is not None else [], 'seen_event': ws.seen_event}
        return project_page(request, pid, 'changes', build)

    @app.get('/p/{pid}/data-sources')
    def data_sources_view(request: Request, pid: str):
        @builder
        def build(d, a, c):
            ws = data.work(d, c, a, cfg.clock(), cards=False)
            status = {s['source_id']: s for s in ws.sources}
            week_ago = reports.utc_text(cfg.clock() - timedelta(days=7))
            rows = []
            for s in control.sources(c, pid):
                if not s['active']:
                    continue
                eid = connect.engine_id(s)
                st = status.get(eid, {})
                kinds = {k for (k, _key), sid in ws.origin.items() if sid == eid}
                records = sum(1 for (k, key), sid in ws.origin.items() if sid == eid and (k, key) in ws.state)
                changed = sum(1 for ev in ws.events if ev['entity_kind'] in kinds and ev['created_at'] >= week_ago
                              and ws.origin.get((ev['entity_kind'], ev['entity_key'])) == eid)
                code = st.get('error_code')
                fetch = source_io.status(c, s['source_id']) or {}
                # Sprint 12 (E07): a read put off (file locked or being saved) keeps the last correct state — and says so
                late = fetch.get('outcome') == 'DEFERRED' and st.get('status') == 'AVAILABLE'
                rows.append({'name': s['name'], 'type': s['type'], 'owner': s.get('owner') or '—', 'primary': s['is_primary'],
                             'status': st.get('status', 'NOT_INGESTED'), 'last_valid': st.get('last_valid_as_of'),
                             'last_read': st.get('last_checked_utc'), 'business_state': st.get('business_state'),
                             'business_updated': st.get('business_updated_at'), 'business_age': st.get('business_age_days'),
                             'records': records, 'changed_7d': changed,
                             'error': error_text(code).capitalize() + '.' if code else '',
                             'deferred': f"Ostatnia próba odczytu odroczona: {error_text(fetch.get('code'))}. Pokazano ostatni poprawny stan." if late else '',
                             'admin_href': f"/admin/sources/{quote(s['source_id'])}" if a.user.get('system_role') == 'ADMIN' else ''})
            return {'source': data.source_of_ws(ws), 'rows': rows}
        return project_page(request, pid, 'data-sources', build)

    install_extra_tasks(app, cfg, dbs, user_of, render, project_page)

    @app.post('/p/{pid}/seen')
    def mark_seen(request: Request, pid: str, body: bytes = Depends(forms.body_of)):
        with dbs() as (dconn, aconn):
            user = user_of(request, aconn)
            form = forms.parse_form(body, user, cfg.max_body)
            access = data.access_for(user, pid, cfg.root)
            data.mark_seen(dconn, aconn, access, cfg.clock())
        back = (form.get('next') or [''])[0]
        target = back if (back == '/home' or back.startswith(f'/p/{pid}/')) and '//' not in back and '\\' not in back else f'/p/{quote(pid)}/dashboard'
        return RedirectResponse(target, status_code=303)


def extra_context(dconn, aconn, access, include_closed: bool = False) -> dict:
    """Additional tasks the user may see + the people they may assign (docs/EXTRA_TASKS.md)."""
    me = access.user['username']
    members = [m for m in local_tasks.members(aconn, access.project_id)
               if access.is_pm or m['username'] == me or local_tasks.department_of(access.entry, m['role']) in access.departments]
    return {'extra': local_tasks.listing(dconn, aconn, access.user, access.project_id, include_closed=include_closed), 'members': members}


def install_extra_tasks(app, cfg, dbs, user_of, render, project_page) -> None:
    from starlette.exceptions import HTTPException

    def back_to(pid: str, form: dict, key: str = '') -> str:
        view = (form.get('next') or ['extra-tasks'])[0]
        view = view if view in ('my-tasks', 'extra-tasks', 'dashboard') else 'extra-tasks'
        return f'/p/{quote(pid)}/{view}' + (f'?created={quote(key)}#lt-{quote(key)}' if key else '')

    @app.get('/p/{pid}/extra-tasks')
    def extra_list(request: Request, pid: str, error: str = ''):
        def build(d, a, c):
            return {**extra_context(d, c, a, include_closed=True), 'error': error[:200]}
        build.control = True
        return project_page(request, pid, 'extra-tasks', build)

    @app.post('/p/{pid}/extra-tasks')
    def extra_create(request: Request, pid: str, body: bytes = Depends(forms.body_of)):
        with dbs() as (dconn, aconn):
            user = user_of(request, aconn)
            form = forms.parse_form(body, user, cfg.max_body)
            data.access_for(user, pid, cfg.root)
            try:
                key = local_tasks.create(dconn, aconn, user, pid, form, cfg.clock())
            except local_tasks.TaskError as exc:
                return RedirectResponse(back_to(pid, form).split('?')[0] + f'?error={quote(str(exc))}#extra-tasks', status_code=303)
            except local_tasks.NotFound as exc:
                raise HTTPException(404) from exc
        return RedirectResponse(back_to(pid, form, key), status_code=303)

    @app.get('/p/{pid}/extra-tasks/{key}')
    def extra_detail(request: Request, pid: str, key: str, error: str = ''):
        def build(d, a, c):
            try:
                task = local_tasks.get(d, c, a.user, pid, key)
            except local_tasks.NotFound as exc:
                raise HTTPException(404) from exc
            return {'task': task, **extra_context(d, c, a), 'error': error[:200]}
        build.control = True
        return project_page(request, pid, 'extra-task', build)

    @app.post('/p/{pid}/extra-tasks/{key}')
    def extra_change(request: Request, pid: str, key: str, body: bytes = Depends(forms.body_of)):
        with dbs() as (dconn, aconn):
            user = user_of(request, aconn)
            form = forms.parse_form(body, user, cfg.max_body)
            data.access_for(user, pid, cfg.root)
            target = f'/p/{quote(pid)}/extra-tasks/{quote(key)}'
            try:
                if (form.get('action') or [''])[0] == 'comment':
                    local_tasks.comment(dconn, aconn, user, pid, key, (form.get('comment') or [''])[0], cfg.clock())
                else:
                    local_tasks.update(dconn, aconn, user, pid, key, {k: v for k, v in form.items() if k in local_tasks.EDITABLE + ('version',)},
                                       cfg.clock())
            except local_tasks.TaskError as exc:
                return RedirectResponse(f'{target}?error={quote(str(exc))}', status_code=303)
            except local_tasks.NotFound as exc:
                raise HTTPException(404) from exc
        return RedirectResponse(target, status_code=303)
