"""Sprint 11: pages of the main menu — Pulpit (/home), Moje zadania (/tasks), Informacje (/info), Statystyki (/stats)
and Pomoc (/help) — built from the same per-project workspaces as the project views (data.work: one ACL projection per
project the user belongs to). Nothing is cached, copied or written to a source; quick tasks are application tasks
(local_tasks) and are marked as such everywhere."""
from __future__ import annotations

from datetime import date, datetime, time, timedelta
from pathlib import Path
from urllib.parse import quote, urlencode

from fastapi import Depends, Request
from fastapi.responses import RedirectResponse
from starlette.exceptions import HTTPException

from .. import control, local_tasks, manager_stats, planning, reports, store, workspace
from . import data, forms, help_content

PM = 'PROJECT_MANAGER'
STATIC = Path(__file__).parent / 'static'
QUIET_EVENTS = frozenset({'BASELINE_CREATED', 'SOURCE_RECOVERED', 'SOURCE_READ_SUPERSEDED', 'ROUTING_NO_RULE', 'RECORD_ADDED'})


def _item(ws, tone: str, title: str, sub: str, href: str, impact: str = '', why: str = '') -> dict:
    return {'tone': tone, 'title': title, 'sub': sub, 'href': href, 'project': ws.project_id if ws else '', 'impact': impact, 'why': why}


def _task_link(ws, tid: str) -> str:
    return ws.href('project', f'task-{tid}')


def _impact(ws, kind: str, key: str) -> str:
    return ws.href('impact') + '?' + urlencode({'kind': kind, 'key': key})


def home_model(pairs: list, user: dict, app_tasks: list[dict], today: date) -> dict:
    """The three questions of the engineer's day over every project of the user (department roles: their departments;
    the coordinator additionally the project's risks and decisions)."""
    iso, week = today.isoformat(), (today + timedelta(days=7)).isoformat()
    todo = {'overdue': [], 'today': [], 'week': [], 'handoffs': [], 'extra': [], 'decisions': []}
    blockers, risks, changes = [], [], []
    me = user['username']
    for access, ws in pairs:
        own = {tid: t for tid, t in ws.of('Task').items() if t.get('department') in ws.scope.departments and t.get('status') != 'DONE'}
        for tid, t in sorted(own.items(), key=lambda kv: (kv[1].get('due_date') or '9999', kv[0])):
            due = t.get('due_date') or ''
            title = f"{tid} · {t.get('title', '')}"
            if due and due < iso:
                todo['overdue'].append(_item(ws, 'danger', title, f'termin minął {due} · {t.get("department", "")}', _task_link(ws, tid), _impact(ws, 'task', tid)))
            elif due == iso:
                todo['today'].append(_item(ws, 'warn', title, f'termin dzisiaj · {t.get("department", "")}', _task_link(ws, tid)))
            elif due and due <= week:
                todo['week'].append(_item(ws, 'info', title, f'termin {due} · {t.get("department", "")}', _task_link(ws, tid)))
            readiness = ws.state.get(('Readiness', tid), {}).get('readiness', '')
            if readiness in ('BLOCKED', 'AT_RISK', 'WAITING') or t.get('status') == 'BLOCKED':
                why = planning.readiness_text(ws, tid) or ('status zadania w źródle: zablokowane' if t.get('status') == 'BLOCKED' else
                                                           'zadanie w cyklu zależności lub z brakującym poprzednikiem')
                tone = 'danger' if readiness == 'BLOCKED' or t.get('status') == 'BLOCKED' else 'warn' if readiness == 'AT_RISK' else 'neutral'
                blockers.append(_item(ws, tone, title, why, _task_link(ws, tid), _impact(ws, 'task', tid),
                                      {'BLOCKED': 'zablokowane', 'AT_RISK': 'zagrożone', 'WAITING': 'oczekuje'}.get(readiness, 'zablokowane')))
        for hid, h in sorted(ws.of('HandoffState').items()):
            if h.get('to_department') in ws.scope.departments and h.get('status') == 'READY':
                case = workspace.handoff_case(ws, hid)
                todo['handoffs'].append(_item(ws, 'warn', f"{hid} · {h.get('doc_id') or h.get('source_task_id', '')}" + (f" rew. {h['revision']}" if h.get('revision') else ''),
                                              f"od: {h.get('from_department', '')} — potwierdź odbiór lub odrzuć",
                                              f"/approvals/{quote(case['case_key'])}" if case else ws.href('documents')))
        for c in ws.cases:
            todo['decisions'].append(_item(ws, 'info', c['title'], c['type_label'], f"/approvals/{quote(c['case_key'])}"))
        if ws.is_pm:
            for cid, c in sorted(ws.of('Change').items()):
                if c.get('status') == 'PROPOSED':
                    todo['decisions'].append(_item(ws, 'info', f"{cid} · {c.get('title', '')}", 'proponowana zmiana czeka na decyzję', ws.href('changes', f'chg-{cid}')))
            for c in planning.candidates(ws)[:12]:
                risks.append(_item(ws, c['tone'], c['label'], c['why'], ws.href('project', f"task-{c['key']}") if c['kind'] == 'task' else
                                   ws.href('materials') if c['kind'] == 'material' else ws.href('documents'), _impact(ws, c['kind'], c['key'])))
        events = [e for e in workspace.new_events(ws) if e['entity_kind'] not in ('Snapshot', 'Source') and e['event_type'] not in QUIET_EVENTS]
        if events:
            changes.append({'project': ws.project_id, 'events': events[:6], 'more': max(0, len(events) - 6), 'reviewed': ws.seen_event is not None,
                            'href': ws.href('changes')})
    for lt in app_tasks:
        if lt['assignee'] != me or lt['status'] not in local_tasks.OPEN_STATES:
            continue
        due = lt.get('due_date') or ''
        href = f"/p/{quote(lt['project_id'])}/extra-tasks/{quote(lt['task_key'])}" if lt['project_id'] else f"/tasks/{quote(lt['task_key'])}"
        tone = 'danger' if due and due < iso else 'warn' if due == iso else 'info'
        todo['extra'].append({'tone': tone, 'title': f"{lt['task_key']} · {lt['title']}", 'project': lt['project_id'] or 'bez projektu',
                              'sub': f"zadanie w aplikacji · {'termin ' + due if due else 'bez terminu'}", 'href': href, 'impact': '', 'why': ''})
    counts = {k: len(v) for k, v in todo.items()}
    counts.update(blockers=len(blockers), risks=len(risks), changes=sum(len(c['events']) + c['more'] for c in changes))
    return {'todo': todo, 'blockers': blockers, 'risks': risks, 'changes': changes, 'counts': counts,
            'todo_total': sum(len(v) for v in todo.values()), 'is_pm': any(ws.is_pm for _, ws in pairs)}


TASK_GROUPS = (('overdue', 'Po terminie'), ('today', 'Na dzisiaj'), ('week', 'Najbliższe 7 dni'), ('blocked', 'Zablokowane i oczekujące'),
               ('rest', 'Pozostałe'), ('closed', 'Zakończone'))


def task_groups(rows: list[dict], app_tasks: list[dict], today: date, me: str, kind: str = '') -> list[dict]:
    """Sprint 12: one list of the engineer's work, in the order it should be looked at; tasks of the schedules and of the
    application together (the latter marked). A task is in exactly one group."""
    iso, week = today.isoformat(), (today + timedelta(days=7)).isoformat()
    items = []
    if kind != 'app':
        items += [{'kind': 'source', 'id': r['task_id'], 'title': r['title'], 'href': r['href'], 'project': r['project'], 'who': r['department'],
                   'status': r['status'], 'readiness': r['readiness'], 'due': r['due_date'] or '', 'why': r['why'], 'impact': r['impact'],
                   'confirm': r.get('business_age_days') if r.get('needs_confirmation') else None, 'high': False} for r in rows]
    if kind != 'source':
        items += [{'kind': 'app', 'id': t['task_key'], 'title': t['title'], 'project': t['project_id'] or '', 'status': t['status'], 'readiness': '',
                   'href': f"/p/{quote(t['project_id'])}/extra-tasks/{quote(t['task_key'])}" if t['project_id'] else f"/tasks/{quote(t['task_key'])}",
                   'who': 'Ja' if t['assignee'] == me else t['assignee'], 'due': t.get('due_date') or '', 'why': '', 'impact': '', 'confirm': None,
                   'high': t['priority'] == 'HIGH'} for t in app_tasks]

    def group(i):
        if i['status'] in ('DONE', 'CANCELLED'):
            return 'closed'
        if i['due'] and i['due'] < iso:
            return 'overdue'
        if i['due'] == iso:
            return 'today'
        if i['due'] and i['due'] <= week:
            return 'week'
        return 'blocked' if i['status'] == 'BLOCKED' or i['readiness'] in ('BLOCKED', 'AT_RISK', 'WAITING') else 'rest'
    items.sort(key=lambda i: (i['due'] or '9999', not i['high'], i['project'], i['id']))
    found = {key: [i for i in items if group(i) == key] for key, _ in TASK_GROUPS}
    return [{'key': key, 'label': label, 'items': found[key]} for key, label in TASK_GROUPS if found[key]]


def assignable(aconn, user: dict, pairs: list) -> list[dict]:
    """People the quick task form offers (the server checks the choice again for the chosen project)."""
    me = user['username']
    people: dict[str, dict] = {}
    for access, _ in pairs:
        for m in local_tasks.members(aconn, access.project_id):
            if access.is_pm or m['username'] == me or local_tasks.department_of(access.entry, m['role']) in access.departments:
                people.setdefault(m['username'], {'username': m['username'], 'display_name': m['display_name']})
    for m in local_tasks.colleagues(aconn, me):
        people.setdefault(m['username'], m)
    return sorted(people.values(), key=lambda m: (m['username'] != me, m['display_name']))


LABELS = {'DONE': 'Zakończone', 'IN_PROGRESS': 'W realizacji', 'TODO': 'Do wykonania', 'BLOCKED': 'Zablokowane', 'READY': 'Gotowe do startu',
          'WAITING': 'Oczekują', 'AT_RISK': 'Zagrożone', 'DELIVERED': 'Dostarczone', 'ORDERED': 'Zamówione', 'REQUESTED': 'Zapotrzebowanie',
          'SHORTAGE': 'Brak', **manager_stats.TIMELINESS}


def stats_charts(model: dict, f: manager_stats.Filters) -> dict:
    """Chart geometry for the statistics page; every mark links to /stats/records with the same filters."""
    from . import charts

    def link(metric):
        return lambda value, key: '/stats/records?' + f.query(metric=metric, value=value, part=key)
    series = lambda keys, tones: [(k, LABELS.get(k, manager_stats.TEST_STATES.get(k, k)), tones[k]) for k in keys]
    status = series(manager_stats.STATUSES, manager_stats.STATUS_TONE)
    from .. import workspace as ws_module
    tests = [(k, ws_module.TEST_STATES[k], manager_stats.TEST_TONE[k]) for k in ws_module.TEST_STATES]
    return {
        'progress': charts.hbars([(r['project'], r['counts'], r['project']) for r in model['progress']], status,
                                 lambda value, key: '/stats/records?' + f.query(metric='status' if key else 'project', value=key or value, project=value)),
        'status': charts.hbars([('Wszystkie zadania', model['status'], '')], status, lambda value, key: '/stats/records?' + f.query(metric='status', value=key)),
        'people': charts.hbars([(r['name'], {'source': r['source'], 'app': r['app']}, r['name']) for r in model['people']],
                               [('source', 'z harmonogramu', 'planned'), ('app', 'zadania w aplikacji', 'waiting')], link('person')),
        'departments': charts.hbars([(r['name'], r['counts'], r['name']) for r in model['departments']], series(manager_stats.READINESS, manager_stats.READINESS_TONE),
                                    link('department')),
        'timeliness': charts.hbars([('Zakończone zadania', model['timeliness'], '')], series(manager_stats.TIMELINESS, manager_stats.TIMELINESS_TONE),
                                   lambda value, key: '/stats/records?' + f.query(metric='timeliness', value=key)),
        'materials': charts.hbars([(r['project'], r['counts'], r['project']) for r in model['materials']], series(manager_stats.MATERIAL, manager_stats.MATERIAL_TONE),
                                  lambda value, key: '/stats/records?' + f.query(metric='materials', value=key, project=value)),
        'tests': charts.hbars([(k, v, k) for k, v in sorted(model['tests'].items())], tests,
                              lambda value, key: '/stats/records?' + f.query(metric='tests', value=f'{value}:{key}' if key else value)),
        'backlog': charts.line(model['backlog']),
    }


def install(app, cfg, dbs, user_of, render, gate) -> None:

    def workspaces(dconn, aconn, user, only: list[str] | None = None) -> list:
        out = []
        for pid in sorted(user['projects']):
            if only is not None and pid not in only:
                continue
            try:
                access = data.access_for(user, pid, cfg.root)
            except data.Forbidden:
                continue
            out.append((access, data.work(dconn, aconn, access, cfg.clock(), cards=False)))
        return out

    def names(aconn) -> dict:
        return {p['project_id']: p['name'] for p in control.projects(aconn)}

    def form_context(aconn, user, pairs) -> dict:
        titles = names(aconn)
        return {'quick_projects': [(a.project_id, titles.get(a.project_id) or a.project_id) for a, _ in pairs],
                'quick_people': assignable(aconn, user, pairs)}

    @app.get('/home')
    def home(request: Request, created: str = '', error: str = ''):
        with gate, dbs() as (dconn, aconn):
            user = user_of(request, aconn)
            pairs = workspaces(dconn, aconn, user)
            app_tasks = local_tasks.assigned_everywhere(dconn, user, list(user['projects']))
            model = home_model(pairs, user, app_tasks, reports.warsaw(cfg.clock()).date())
            ctx = form_context(aconn, user, pairs)
            sources = [{'project': a.project_id, **data.source_of_ws(ws)} for a, ws in pairs]
        return render(request, 'home.html', {'active': 'home', 'model': model, 'pairs': [a.project_id for a, _ in pairs], 'sources': sources,
                                             'created': created[:40], 'error': error[:200], 'next': '/home', **ctx})

    @app.post('/tasks/new')
    def quick_task(request: Request, body: bytes = Depends(forms.body_of)):
        with dbs() as (dconn, aconn):
            user = user_of(request, aconn)
            form = forms.parse_form(body, user, cfg.max_body)
            back = (form.get('next') or ['/home'])[0]
            back = back if back in ('/home', '/tasks') else '/home'
            pid = (form.get('project') or [''])[0]
            try:
                if pid:
                    data.access_for(user, pid, cfg.root)
                key = local_tasks.create(dconn, aconn, user, pid or local_tasks.PERSONAL, form, cfg.clock())
            except local_tasks.TaskError as exc:
                return RedirectResponse(f'{back}?error={quote(str(exc))}#quick-task', status_code=303)
            except local_tasks.NotFound as exc:
                raise HTTPException(404) from exc
        return RedirectResponse(f'{back}?created={quote(key)}#quick-task', status_code=303)

    @app.get('/tasks')
    def my_tasks(request: Request, project: str = '', show: str = '', created: str = '', error: str = '', kind: str = ''):
        with gate, dbs() as (dconn, aconn):
            user = user_of(request, aconn)
            pairs = workspaces(dconn, aconn, user)
            today = reports.warsaw(cfg.clock()).date()
            rows = []
            for access, ws in pairs:
                if project and access.project_id != project:
                    continue
                ids = {tid for tid, t in ws.of('Task').items() if t.get('department') in ws.scope.departments
                       and (show == 'all' or t.get('status') != 'DONE')}
                for r in data.task_rows(ws.state, ids, today, access):
                    rows.append({**r, 'project': access.project_id, 'href': ws.href('project', f"task-{r['task_id']}"),
                                 'why': planning.readiness_text(ws, r['task_id']), 'impact': _impact(ws, 'task', r['task_id'])})
            order = {'OVERDUE': 0, 'TODAY': 1, 'FUTURE': 2, 'UNKNOWN': 3}
            rows.sort(key=lambda r: (r['status'] == 'DONE', order[r['date_class']], r['due_date'] or '9999', r['project'], r['task_id']))
            app_tasks = [t for t in local_tasks.assigned_everywhere(dconn, user, list(user['projects']), include_closed=show == 'all')
                         if not project or t['project_id'] == project]
            ctx = form_context(aconn, user, pairs)
        return render(request, 'tasks.html', {'active': 'tasks', 'groups': task_groups(rows, app_tasks, today, user['username'], kind), 'kind': kind,
                                              'source_count': len(rows), 'app_count': len(app_tasks), 'project': project, 'show': show,
                                              'projects': [a.project_id for a, _ in pairs], 'today': today.isoformat(),
                                              'created': created[:40], 'error': error[:200], 'next': '/tasks', **ctx})

    @app.get('/tasks/{key}')
    def personal_task(request: Request, key: str, error: str = ''):
        with dbs() as (dconn, aconn):
            user = user_of(request, aconn)
            try:
                task = local_tasks.get(dconn, aconn, user, local_tasks.PERSONAL, key)
            except local_tasks.NotFound as exc:
                raise HTTPException(404) from exc
            members = local_tasks.colleagues(aconn, user['username'])
        return render(request, 'extra-task.html', {'active': 'tasks', 'task': task, 'members': members, 'error': error[:200],
                                                   'task_url': f'/tasks/{quote(key)}', 'list_url': '/tasks', 'personal': True})

    @app.post('/tasks/{key}')
    def personal_task_change(request: Request, key: str, body: bytes = Depends(forms.body_of)):
        with dbs() as (dconn, aconn):
            user = user_of(request, aconn)
            form = forms.parse_form(body, user, cfg.max_body)
            target = f'/tasks/{quote(key)}'
            try:
                if (form.get('action') or [''])[0] == 'comment':
                    local_tasks.comment(dconn, aconn, user, local_tasks.PERSONAL, key, (form.get('comment') or [''])[0], cfg.clock())
                else:
                    local_tasks.update(dconn, aconn, user, local_tasks.PERSONAL, key,
                                       {k: v for k, v in form.items() if k in local_tasks.EDITABLE + ('version',)}, cfg.clock())
            except local_tasks.TaskError as exc:
                return RedirectResponse(f'{target}?error={quote(str(exc))}', status_code=303)
            except local_tasks.NotFound as exc:
                raise HTTPException(404) from exc
        return RedirectResponse(target, status_code=303)

    @app.get('/info')
    def information(request: Request, category: str = '', project: str = ''):
        from .. import reminders
        with gate, dbs() as (dconn, aconn):
            user = user_of(request, aconn)
            pairs = workspaces(dconn, aconn, user, [project] if project else None)
            groups = []
            for access, ws in pairs:
                queue = data.notifications(dconn, access, cfg.clock())
                due = [{**r, 'at_local': reports.local_text(r['created_at'])} for r in reminders.for_role(dconn, access.project_id, access.role)]
                groups += [{**g, 'project': access.project_id} for g in workspace.info_center(ws, queue, due)]
        order = {'APPROVAL': 0, 'ACTION': 1, 'DEADLINE': 2, 'WARNING': 3, 'INFO': 4}
        groups.sort(key=lambda g: (order[g['category']], g['deadline'] or '9999', g['project'], g['subject']))
        counts = {k: sum(g['category'] == k for g in groups) for k in workspace.CATEGORIES}
        chosen = category if category in workspace.CATEGORIES else ''
        mail_ok = PM in user['projects'].values() or user.get('mail_triage')
        return render(request, 'info.html', {'active': 'info', 'groups': [g for g in groups if not chosen or g['category'] == chosen], 'counts': counts,
                                             'categories': workspace.CATEGORIES, 'category': chosen, 'project': project,
                                             'projects': sorted(user['projects']), 'mail_ok': mail_ok})

    # --- statistics (coordinator) ---

    def stats_inputs(dconn, aconn, user, managed: list[str], f: manager_stats.Filters) -> list:
        now = cfg.clock()
        today = reports.warsaw(now).date()
        meta = {p['project_id']: p for p in control.projects(aconn)}
        out = []
        for access, ws in workspaces(dconn, aconn, user, managed):
            pid = access.project_id
            people = {m['username']: m['display_name'] for m in local_tasks.members(aconn, pid)}
            extra = [{**t, 'assignee_name': people.get(t['assignee'], t['assignee'])}
                     for t in local_tasks.listing(dconn, aconn, user, pid, include_closed=True)]
            done = {}
            for key, at in dconn.execute("SELECT entity_key, max(created_at) FROM change_events WHERE project_id = ? AND entity_kind = 'Task' "
                                         "AND event_type = 'TASK_STATUS_CHANGED' AND new_value = 'DONE' AND created_at <= ? GROUP BY entity_key",
                                         (pid, reports.utc_text(now))):
                done[key] = reports.warsaw(datetime.fromisoformat(at.replace('Z', '+00:00'))).date().isoformat()
            out.append(manager_stats.ProjectData(ws, meta.get(pid, {}), extra, done, history(dconn, access, today, now, f)))
        return out

    def history(dconn, access, today: date, now: datetime, f: manager_stats.Filters) -> list:
        """Overdue tasks on sample days from the activations of the primary workbook in effect on each day (no filling)."""
        points, cache = [], {}
        for day in manager_stats.sample_days(today, f.period):
            local_end = datetime.combine(day, time(23, 59, 59), tzinfo=reports.warsaw(now).tzinfo)
            moment = reports.utc_text(min(local_end, now))
            active = store.current_activations(dconn, access.project_id, moment).get(access.entry['workbook'])
            if active is None:
                continue
            if active not in cache:
                got = store.raw_state_at(dconn, access.project_id, access.entry['workbook'], moment)
                cache[active] = got[0] if got else None
            if cache[active] is not None:
                points.append((day.isoformat(), manager_stats.overdue_at(cache[active], day, f)))
        return points

    def stats_filters(user, project, department, person, period):
        managed = sorted(pid for pid, role in user['projects'].items() if role == PM)
        if not managed:
            raise data.Forbidden('stats')
        f = manager_stats.Filters(project if project in managed else '', department[:80], person[:80],
                                  manager_stats.PERIODS.get(period, 30))
        return managed, f

    @app.get('/stats')
    def stats(request: Request, project: str = '', department: str = '', person: str = '', period: str = '30'):
        with gate, dbs() as (dconn, aconn):
            user = user_of(request, aconn)
            managed, f = stats_filters(user, project, department, person, period)
            inputs = stats_inputs(dconn, aconn, user, [f.project] if f.project else managed, f)
            today = reports.warsaw(cfg.clock()).date()
            model = manager_stats.build(inputs, f, today)
            unavailable = [s for s in ({'project': p.ws.project_id, **data.source_of_ws(p.ws)} for p in inputs) if s['status'] != 'AVAILABLE']
            every = [t for p in inputs for t in p.ws.of('Task').values()]
            options = {'departments': sorted({t.get('department') for t in every if t.get('department')}),
                       'people': sorted({t.get('owner') for t in every if t.get('owner')} | {x['assignee_name'] for p in inputs for x in p.extra})}
        return render(request, 'stats.html', {'active': 'stats', 'model': model, 'f': f, 'managed': managed, 'options': options,
                                              'charts': stats_charts(model, f), 'labels': LABELS, 'unavailable': unavailable,
                                              'periods': manager_stats.PERIODS, 'today': today.isoformat()})

    @app.get('/stats/records')
    def stats_records(request: Request, metric: str = '', value: str = '', project: str = '', department: str = '', person: str = '', period: str = '30',
                      part: str = ''):
        if metric not in manager_stats.METRICS:
            raise HTTPException(404)
        with gate, dbs() as (dconn, aconn):
            user = user_of(request, aconn)
            managed, f = stats_filters(user, project, department, person, period)
            inputs = stats_inputs(dconn, aconn, user, [f.project] if f.project else managed, f)
            result = manager_stats.records(inputs, f, metric, value[:120], reports.warsaw(cfg.clock()).date(), part[:20])
        return render(request, 'stats_records.html', {'active': 'stats', 'result': result, 'f': f, 'labels': LABELS})

    # --- help ---

    @app.get('/help')
    def help_index(request: Request, q: str = ''):
        with dbs() as (_, aconn):
            user_of(request, aconn)
        found = help_content.search(q[:80]) if q.strip() else None
        return render(request, 'help.html', {'active': 'help', 'q': q[:80], 'found': found, 'sections': help_content.SECTIONS,
                                             'topics': help_content.topics()})

    @app.get('/help/{topic_id}')
    def help_topic(request: Request, topic_id: str):
        with dbs() as (_, aconn):
            user = user_of(request, aconn)
        topic = help_content.topic(topic_id)
        if topic is None:
            raise HTTPException(404)
        # Sprint 12 (A-03): no button to a place the reader may not open (the text of the topic stays)
        may = {'/admin': user['system_role'] == 'ADMIN', '/stats': PM in user['projects'].values()}
        topic['links'] = [(label, href) for label, href in topic['links']
                          if all(ok for prefix, ok in may.items() if href == prefix or href.startswith(prefix + '/'))]
        shot = topic['shot'] if topic['shot'] and (STATIC / 'help' / f"{topic['shot']}.jpg").exists() else None
        related = [t for t in help_content.topics(topic['section']) if t['id'] != topic_id]
        return render(request, 'help_topic.html', {'active': 'help', 'topic': topic, 'shot': shot, 'related': related})
