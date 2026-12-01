"""Sprint 11 project views: the schedule (Gantt), the relation map and the delay impact analysis — read-only, computed by
project_flow.planning on the user's workspace projection (one projection per request, PF-008)."""
from __future__ import annotations

from fastapi import Request
from fastapi.responses import JSONResponse

from .. import control, planning
from . import data

MAP_VIEWS = ('departments', 'tasks', 'documents', 'impact')


def map_model(ws, view: str, focus: str) -> dict:
    if view == 'tasks':
        return planning.map_tasks(ws, focus)
    if view == 'documents':
        return planning.map_documents(ws, focus)
    if view == 'impact':
        kind, _, key = focus.partition(':')
        return planning.map_impact(ws, kind, key)
    return planning.map_departments(ws)


def install(app, cfg, dbs, user_of, render, project_page, gate) -> None:
    def builder(fn):
        fn.control = True
        return fn

    def project_dates(aconn, pid: str) -> dict:
        return next((p for p in control.projects(aconn) if p['project_id'] == pid), {})

    @app.get('/p/{pid}/schedule')
    def schedule_view(request: Request, pid: str):
        @builder
        def build(d, a, c):
            ws = data.work(d, c, a, cfg.clock(), cards=False)
            model = planning.schedule(ws, project_dates(c, pid)) if ws.state else None
            return {'source': data.source_of_ws(ws), 'model': model, 'tones': planning.TONES}  # JSON: |tojson (HTML-safe)
        return project_page(request, pid, 'schedule', build)

    @app.get('/p/{pid}/flow')
    def map_view(request: Request, pid: str, view: str = 'departments', focus: str = ''):
        @builder
        def build(d, a, c):
            ws = data.work(d, c, a, cfg.clock(), cards=False)
            chosen = view if view in MAP_VIEWS else 'departments'
            model = map_model(ws, chosen, focus[:120]) if ws.state else None
            return {'source': data.source_of_ws(ws), 'model': model, 'view': chosen, 'focus': focus[:120],
                    'departments': sorted({t.get('department') for t in ws.of('Task').values() if t.get('department')}),
                    'documents': sorted(ws.of('Document')), 'problems': planning.candidates(ws) if ws.state else []}
        return project_page(request, pid, 'flow', build)

    @app.get('/api/p/{pid}/map')
    def map_api(request: Request, pid: str, view: str = 'departments', focus: str = ''):
        with gate, dbs() as (dconn, aconn):
            user = user_of(request, aconn)
            access = data.access_for(user, pid, cfg.root)
            ws = data.work(dconn, aconn, access, cfg.clock(), cards=False)
            model = map_model(ws, view if view in MAP_VIEWS else 'departments', focus[:120]) if ws.state else {'nodes': [], 'edges': []}
        return JSONResponse({'project_id': pid, **model})

    @app.get('/p/{pid}/impact')
    def impact_view(request: Request, pid: str, kind: str = '', key: str = '', focus: str = ''):
        if focus and not key:  # the problem picker sends "kind:key"
            kind, _, key = focus.partition(':')

        @builder
        def build(d, a, c):
            ws = data.work(d, c, a, cfg.clock(), cards=False)
            result = planning.impact(ws, kind[:20], key[:80]) if kind and key and ws.state else None
            return {'source': data.source_of_ws(ws), 'result': result, 'kind': kind[:20], 'key': key[:80],
                    'problems': planning.candidates(ws) if ws.state else []}
        return project_page(request, pid, 'impact', build)
