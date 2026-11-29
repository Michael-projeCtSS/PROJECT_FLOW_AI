"""Automate Foundation web views: rule editor (versions, approval for activation) and simulator. Admin only, CSRF on
every POST. The simulator shows event identifiers and logical recipients, not cell values (old/new values are used
only to evaluate conditions on the server)."""
from __future__ import annotations

import re
from urllib.parse import quote

from fastapi import Request
from fastapi.responses import RedirectResponse

from .. import approvals, automate, connect, control, reports
from .. import automation_runtime as runtime
from ..workflow import EVENT_TYPES, PRIORITIES, ROLES, SELECTORS, Event
from . import data

CONDITION_ROWS = 5


def install(app, cfg, dbs, user_of, render, read_form, one, admin_of) -> None:
    def form_rule(form: dict) -> dict:
        return {'name': one(form, 'name'), 'project_id': one(form, 'project_id'), 'event_type': one(form, 'event_type'),
                'conditions': [{'field': one(form, f'cond_field_{i}'), 'op': one(form, f'cond_op_{i}', 'eq'),
                                'value': one(form, f'cond_value_{i}')} for i in range(CONDITION_ROWS)],
                'departments': form.get('departments', []), 'recipients': form.get('recipients', []),
                'priority': one(form, 'priority', 'NORMAL'), 'action': one(form, 'action'),
                'escalation_hours': one(form, 'escalation_hours'), 'escalation_to': form.get('escalation_to', [])}

    def editor(request, aconn, values: dict, rule_key: str | None = None, error: str = '', history=None, blocked: bool = False):
        return render(request, 'automation_rule.html', {
            'active': 'admin-automation', 'values': values, 'rule_key': rule_key, 'error': error, 'history': history or [],
            'projects': [p for p in control.projects(aconn) if p['status'] != 'ARCHIVED'],
            'departments': control.departments(aconn, active_only=True), 'event_types': sorted(EVENT_TYPES),
            'roles': ROLES, 'selectors': SELECTORS, 'priorities': PRIORITIES, 'actions': automate.ACTIONS,
            'operators': automate.OPERATORS, 'fields': automate.EVENT_FIELDS, 'rows': range(CONDITION_ROWS), 'blocked': blocked},
            400 if error else 200)

    def values_of(rule: dict) -> dict:
        d = rule['definition']
        return {'name': rule['name'], 'project_id': rule['project_id'] or '', 'event_type': rule['event_type'],
                'conditions': d['conditions'], 'departments': d['departments'], 'recipients': d['recipients'],
                'priority': d['priority'], 'action': d['action'],
                'escalation_hours': str(d['escalation']['after_hours']) if d['escalation'] else '',
                'escalation_to': d['escalation']['to'] if d['escalation'] else []}

    @app.get('/admin/automation')
    def automation(request: Request, done: str = ''):
        message = ('Zmieniono status wersji.' if done == 'status' else f'Zapisano wersję {done}.' if re.fullmatch(r'v\d{1,4}', done)
                   else 'Zapisano ustawienia automatyzacji.' if done == 'settings'
                   else f'Utworzono sprawę aktywacji {done[11:]} — decyzję podejmuje kierownik projektu w Zatwierdzeniach.'
                   if re.fullmatch(r'activation-AC-\d{6}', done) else '')
        with dbs() as (_, aconn):
            admin_of(request, aconn)
            return render(request, 'automation.html', {'active': 'admin-automation', 'rules': automate.rules(aconn),
                                                       'actions': automate.ACTIONS, 'message': message, 'settings': runtime.settings(aconn),
                                                       'blocked': {r['rule_key'] for r in automate.rules(aconn) if runtime.blocked(aconn, r['rule_key'])}})

    @app.get('/admin/automation/new')
    def automation_new(request: Request):
        with dbs() as (_, aconn):
            admin_of(request, aconn)
            return editor(request, aconn, {'priority': 'NORMAL', 'action': 'INTERNAL_NOTIFICATION', 'conditions': []})

    @app.post('/admin/automation')
    async def automation_create(request: Request):
        with dbs() as (_, aconn):
            actor = admin_of(request, aconn)
            form = await read_form(request, actor)
            values = form_rule(form)
            try:
                key, _ = automate.save(aconn, actor, values)
            except automate.AutomateError as exc:
                return editor(request, aconn, values, error=str(exc))
        return RedirectResponse(f'/admin/automation/{quote(key)}', status_code=303)

    def sim_user(request, aconn) -> dict:
        """C08: rule editing is administrative; simulating on real project data needs the project manager role in that
        project; synthetic events (no project data) are open to administrators and project managers."""
        user = user_of(request, aconn)
        if user['system_role'] != 'ADMIN' and 'PROJECT_MANAGER' not in user['projects'].values():
            raise data.Forbidden('simulator')
        return user

    @app.get('/admin/automation/simulate')
    def simulate_form(request: Request):
        with dbs() as (_, aconn):
            user = sim_user(request, aconn)
            return simulator(request, aconn, user, {'source': 'test' if user['system_role'] == 'ADMIN' else 'history', 'limit': '50'})

    def simulator(request, aconn, user, values: dict, results=None, error: str = '', status: int = 200):
        managed = {pid for pid, role in user['projects'].items() if role == 'PROJECT_MANAGER'}
        return render(request, 'automation_simulate.html', {
            'active': 'admin-automation' if user['system_role'] == 'ADMIN' else 'simulator', 'values': values, 'results': results,
            'error': error, 'managed': managed,
            'projects': [p for p in control.projects(aconn) if p['status'] != 'ARCHIVED'
                         and (user['system_role'] == 'ADMIN' or p['project_id'] in managed)],
            'rules': [r for r in automate.rules(aconn) if r['status'] != 'RETIRED'], 'event_types': sorted(EVENT_TYPES)},
            400 if error else status)

    @app.post('/admin/automation/simulate')
    async def simulate_run(request: Request):
        with dbs() as (dconn, aconn):
            user = sim_user(request, aconn)
            form = await read_form(request, user)
            values = {k: one(form, k) for k in ('project_id', 'rule', 'source', 'limit', 'event_type', 'entity_kind',
                                                'entity_key', 'field', 'old', 'new', 'entity_fields')}
            if values['source'] != 'test' and user['projects'].get(values['project_id']) != 'PROJECT_MANAGER':
                control.audit(aconn, user, 'SIMULATION_DENIED', project_id=values['project_id'][:32] or None, result='DENIED')
                raise data.Forbidden('simulation')
            try:
                return simulator(request, aconn, user, values, run_simulation(dconn, aconn, values))
            except automate.AutomateError as exc:
                return simulator(request, aconn, user, values, error=str(exc))

    def synthetic_fields(text: str) -> dict[str, str]:
        fields = {}
        for line in text.splitlines()[:20]:
            name, sep, value = line.partition('=')
            name = name.strip()
            if not sep or not name:
                continue
            if not re.fullmatch(r'[a-z][a-z0-9_]{0,39}', name):
                raise automate.AutomateError(f'Pole syntetyczne „{name[:40]}”: małe litery, cyfry i podkreślenia.')
            fields[name] = value.strip()[:120]
        return fields

    def run_simulation(dconn, aconn, values: dict) -> dict:
        pid = values['project_id']
        entry = next((e for e in data.registry_projects(cfg.root) if e['project_id'] == pid), None)
        if entry is None:
            raise automate.AutomateError('Wybierz aktywny projekt.')
        synthetic = values['source'] == 'test'
        if values['rule']:
            key, _, version = values['rule'].partition(':')
            candidates = [automate.rule_version(aconn, key, int(version) if version.isdigit() else -1)]
        else:  # all non-retired rules: the approved version where one exists, otherwise the latest
            candidates = []
            for r in automate.rules(aconn):
                if r['status'] == 'RETIRED':
                    continue
                candidates.append(automate.rule_version(aconn, r['rule_key'], r['approved'] or r['version']))
        now = cfg.clock()
        moment = reports.utc_text(now)
        if synthetic:  # C08: no project data at all — only what the user typed
            if values['event_type'] not in EVENT_TYPES:
                raise automate.AutomateError('Zdarzenie testowe: wybierz typ zdarzenia.')
            fields = {k: values[k].strip()[:120] for k in ('entity_kind', 'entity_key', 'field', 'old', 'new')}
            events = [Event(values['event_type'], fields['entity_kind'] or 'Task', fields['entity_key'], fields['field'],
                            fields['old'], fields['new'])]
            look = {(events[0].entity_kind, events[0].entity_key): synthetic_fields(values['entity_fields'])}
        else:
            look = connect.project_state(dconn, entry, moment)['state'] or {}
            limit = int(values['limit']) if values['limit'].isdigit() else 50
            events = automate.history_events(dconn, pid, moment, limit)
        results = automate.simulate(candidates, events, look, entry.get('workflow') or {}, pid)
        return {'items': results, 'events': len(events), 'matched': sum(1 for r in results if r['rules']), 'synthetic': synthetic,
                'rules': [f"{c['rule_key']} v{c['version']}" for c in candidates], 'state_available': bool(look)}

    @app.post('/admin/automation/settings')
    async def automation_settings(request: Request):
        with dbs() as (_, aconn):
            actor = admin_of(request, aconn)
            form = await read_form(request, actor)
            run, day = one(form, 'max_run', '50'), one(form, 'max_day', '100')
            try:
                runtime.set_settings(aconn, actor, one(form, 'kill_switch') == '1', int(run) if run.isdigit() else 0,
                                     int(day) if day.isdigit() else 0, cfg.security_clock())
            except runtime.ActivationError as exc:
                raise control.ControlError(str(exc)) from exc
        return RedirectResponse('/admin/automation?done=settings', status_code=303)

    @app.post('/admin/automation/process')
    async def automation_process(request: Request):
        with dbs() as (dconn, aconn):
            actor = admin_of(request, aconn)
            await read_form(request, actor)
            result = runtime.process(aconn, dconn, cfg.clock())
            control.audit(aconn, actor, 'AUTOMATION_PROCESSED', new={k: v for k, v in result.items() if k != 'projects'})
        return RedirectResponse('/admin/automation/runs?done=1', status_code=303)

    @app.get('/admin/automation/runs')
    def automation_runs(request: Request, done: str = ''):
        with dbs() as (dconn, aconn):
            admin_of(request, aconn)
            return render(request, 'automation_runs.html', {'active': 'admin-automation', 'runs': runtime.runs(dconn),
                                                            'settings': runtime.settings(aconn), 'done': bool(done)})

    @app.post('/admin/automation/{rule_key}/activate')
    async def automation_activate(request: Request, rule_key: str):
        with dbs() as (dconn, aconn):
            actor = admin_of(request, aconn)
            form = await read_form(request, actor)
            version = one(form, 'version')
            try:
                key = runtime.request_activation(aconn, dconn, actor, rule_key[:20], int(version) if version.isdigit() else -1,
                                                 one(form, 'project_id'), cfg.clock())
            except (runtime.ActivationError, automate.AutomateError, approvals.ApprovalError) as exc:
                raise control.ControlError(str(exc)) from exc
        return RedirectResponse(f'/admin/automation?done=activation-{key}', status_code=303)

    @app.post('/admin/automation/{rule_key}/block')
    async def automation_block(request: Request, rule_key: str):
        with dbs() as (_, aconn):
            actor = admin_of(request, aconn)
            form = await read_form(request, actor)
            try:
                runtime.set_block(aconn, actor, rule_key[:20], one(form, 'blocked') == '1', cfg.security_clock())
            except runtime.ActivationError as exc:
                raise control.ControlError(str(exc)) from exc
        return RedirectResponse(f'/admin/automation/{quote(rule_key[:20])}', status_code=303)

    @app.get('/admin/automation/{rule_key}')
    def automation_rule(request: Request, rule_key: str):
        with dbs() as (_, aconn):
            admin_of(request, aconn)
            history = automate.versions(aconn, rule_key[:20])
            if not history:
                raise control.ControlError('Nie znaleziono reguły.')
            return editor(request, aconn, values_of(history[0]), rule_key=history[0]['rule_key'], history=history,
                          blocked=runtime.blocked(aconn, history[0]['rule_key']))

    @app.post('/admin/automation/{rule_key}')
    async def automation_update(request: Request, rule_key: str):
        with dbs() as (_, aconn):
            actor = admin_of(request, aconn)
            form = await read_form(request, actor)
            history = automate.versions(aconn, rule_key[:20])
            if not history:
                raise control.ControlError('Nie znaleziono reguły.')
            try:
                if one(form, 'status'):
                    version = one(form, 'version')
                    automate.set_status(aconn, actor, history[0]['rule_key'], int(version) if version.isdigit() else -1, one(form, 'status'))
                    done = 'status'
                else:
                    _, version = automate.save(aconn, actor, form_rule(form), history[0]['rule_key'])
                    done = f'v{version}'
            except automate.AutomateError as exc:
                return editor(request, aconn, form_rule(form) if not one(form, 'status') else values_of(history[0]),
                              rule_key=history[0]['rule_key'], error=str(exc), history=history)
        return RedirectResponse(f'/admin/automation?done={done}', status_code=303)
