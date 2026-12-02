"""Scheduler admin views ("Harmonogram automatyzacji"): jobs, queue, runs, stop/resume, run now. Admin, CSRF, audit."""
from __future__ import annotations

from fastapi import Depends, Request
from fastapi.responses import RedirectResponse

from .. import control, scheduler
from . import data, forms


def install(app, cfg, dbs, user_of, render, read_form, one, admin_of) -> None:
    @app.get('/admin/scheduler')
    def scheduler_page(request: Request, done: str = ''):
        with dbs() as (_, aconn):
            admin_of(request, aconn)
            jobs = scheduler.jobs(aconn)
            return render(request, 'admin_scheduler.html', {
                'active': 'admin-scheduler', 'jobs': jobs, 'runs': scheduler.runs(aconn), 'settings': scheduler.settings(aconn),
                'types': scheduler.JOB_TYPES, 'done': done[:40],
                'queue': {'due_enabled': sum(1 for j in jobs if j['enabled'] and j['status'] == 'IDLE'),
                          'running': sum(1 for j in jobs if j['status'] == 'RUNNING'), 'failed': sum(1 for j in jobs if j['status'] == 'FAILED'),
                          'enabled': sum(1 for j in jobs if j['enabled'])},
                'thread': cfg.scheduler_thread})

    @app.post('/admin/scheduler/settings')
    async def scheduler_settings(request: Request):
        with dbs() as (_, aconn):
            actor = admin_of(request, aconn)
            form = await read_form(request, actor)
            limit = one(form, 'max_jobs', '20')
            try:
                scheduler.set_settings(aconn, actor, one(form, 'kill_switch') == '1', int(limit) if limit.isdigit() else 0, cfg.security_clock())
            except scheduler.SchedulerError as exc:
                raise control.ControlError(str(exc)) from exc
        return RedirectResponse('/admin/scheduler?done=settings', status_code=303)

    @app.post('/admin/scheduler/jobs/{job_id}/toggle')
    async def scheduler_toggle(request: Request, job_id: int):
        with dbs() as (_, aconn):
            actor = admin_of(request, aconn)
            form = await read_form(request, actor)
            try:
                scheduler.set_enabled(aconn, actor, job_id, one(form, 'enabled') == '1', cfg.security_clock())
            except scheduler.SchedulerError as exc:
                raise control.ControlError(str(exc)) from exc
        return RedirectResponse('/admin/scheduler?done=toggle', status_code=303)

    @app.post('/admin/scheduler/jobs/{job_id}/run')
    def scheduler_run(request: Request, job_id: int, body: bytes = Depends(forms.body_of)):
        with dbs() as (dconn, aconn):
            actor = admin_of(request, aconn)
            forms.parse_form(body, actor)
            try:
                outcome = scheduler.run_job(aconn, dconn, cfg.root, job_id, 'MANUAL', now_real=cfg.security_clock(), now_business=cfg.clock(),
                                            owner='web', actor=actor)
            except scheduler.SchedulerError as exc:
                raise control.ControlError(str(exc)) from exc
        return RedirectResponse(f'/admin/scheduler?done=run-{outcome}', status_code=303)

    @app.post('/admin/scheduler/tick')
    def scheduler_tick(request: Request, body: bytes = Depends(forms.body_of)):
        with dbs() as (dconn, aconn):
            actor = admin_of(request, aconn)
            forms.parse_form(body, actor)
            report = scheduler.tick(aconn, dconn, cfg.root, now_real=cfg.security_clock(), now_business=cfg.clock(), owner='web')
            control.audit(aconn, actor, 'SCHEDULER_TICK', new={'killed': report['killed'], 'ran': report['ran'], 'recovered': report['recovered']})
        return RedirectResponse('/admin/scheduler?done=tick', status_code=303)

    _ = data  # data.Forbidden is raised by admin_of
