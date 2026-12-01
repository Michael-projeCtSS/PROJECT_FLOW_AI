"""Sprint 09 / ETAP D: the 6-step new-project wizard with templates and resumable drafts (administrators only).
Every step is saved as a draft; the project is created by the existing control.create_project and the participants'
roles by control.set_project_role — duty separation and access requests are unchanged. The single-form page
/admin/projects/new stays as the advanced configuration."""
from __future__ import annotations

from datetime import date
from urllib.parse import quote

from fastapi import Depends, Request
from fastapi.responses import RedirectResponse

from .. import control, project_templates, reports
from ..workflow import ROLES
from . import data, forms


def install(app, cfg, dbs, user_of, render) -> None:
    def admin_of(request: Request, aconn) -> dict:
        user = user_of(request, aconn)
        if user['system_role'] != 'ADMIN':
            control.audit(aconn, user, 'ADMIN_ACCESS_DENIED', target=request.url.path, result='DENIED')
            raise data.Forbidden('admin')
        return user

    def today() -> date:
        return reports.warsaw(cfg.clock()).date()

    def page(request, aconn, actor, step: int, values: dict, draft_id: int | None, error: str = '', message: str = '', status: int = 200):
        users = [u for u in control.users(aconn) if u['active']]
        deps = control.departments(aconn, active_only=True)
        chosen = {int(d) for d in values.get('departments') or [] if str(d).isdigit()}
        return render(request, 'admin_project_wizard.html', {
            'active': 'admin-projects', 'step': step, 'steps': project_templates.STEPS, 'values': values, 'draft_id': draft_id,
            'templates': project_templates.TEMPLATES, 'source_labels': project_templates.SOURCE_LABELS, 'users': users,
            'user_names': {str(u['id']): u['display_name'] for u in users}, 'departments': deps, 'chosen': chosen,
            'dept_names': [d['name'] for d in deps if d['id'] in chosen], 'roles': ROLES,
            'missing': project_templates.missing_departments(aconn, values.get('template') or 'custom'),
            'drafts': project_templates.drafts(aconn, actor) if step == 0 else [], 'mode': control.duty_mode(aconn),
            'error': error, 'message': message}, status if not error else 400)

    @app.get('/admin/projects/wizard')
    def wizard_start(request: Request, template: str = '', draft: str = ''):
        with dbs() as (_, aconn):
            actor = admin_of(request, aconn)
            if draft.isdigit():
                try:
                    d = project_templates.load(aconn, actor, int(draft))
                except project_templates.DraftError as exc:
                    return page(request, aconn, actor, 0, {}, None, error=str(exc))
                return page(request, aconn, actor, d['step'], d['values'], d['id'], message=f'Wznowiono szkic z {d["updated_at"]}.')
            if template in project_templates.TEMPLATES:
                return page(request, aconn, actor, 1, project_templates.defaults(aconn, template, today()), None)
            return page(request, aconn, actor, 0, {}, None)

    def merge(values: dict, form: dict, step: int) -> dict:
        one = lambda k: (form.get(k) or [''])[0].strip()  # noqa: E731
        v = dict(values)
        if step == 1:
            v.update(project_id=one('project_id').upper()[:32], name=one('name')[:120])
        elif step == 2:
            v.update(customer=one('customer')[:120], description=one('description')[:2000], planned_start=one('planned_start'),
                     planned_end=one('planned_end'))
        elif step == 3:
            v['manager_user_id'] = one('manager_user_id')
            v['participants'] = [{'user_id': one(f'p_user__{i}'), 'role': one(f'p_role__{i}')} for i in range(8)
                                 if one(f'p_user__{i}').isdigit() and one(f'p_role__{i}') in ROLES]
        elif step == 4:
            v['departments'] = [int(d) for d in form.get('departments', []) if str(d).isdigit()]
        elif step == 5:
            v['source_path'] = one('source_path')
        return v

    def check(aconn, values: dict, step: int) -> str:
        if step == 1:
            pid = values.get('project_id', '')
            if not control.PROJECT_CODE.fullmatch(pid):
                return 'Kod projektu: 2–32 znaki, wielkie litery, cyfry i myślniki (np. ZK-L3).'
            if aconn.execute('SELECT 1 FROM projects WHERE project_id = ?', (pid,)).fetchone():
                return 'Projekt o tym kodzie już istnieje.'
            if not 2 <= len(values.get('name', '')) <= 120:
                return 'Nazwa projektu: od 2 do 120 znaków.'
        if step == 4 and not values.get('departments'):
            return 'Wybierz co najmniej jeden dział.'
        if step == 5:
            try:
                control.validate_source_path(cfg.root, values.get('source_path', ''))
            except control.ControlError as exc:
                return str(exc)
        return ''

    @app.post('/admin/projects/wizard')
    def wizard_step(request: Request, body: bytes = Depends(forms.body_of)):
        with dbs() as (_, aconn):
            actor = admin_of(request, aconn)
            form = forms.parse_form(body, actor, cfg.max_body)
            one = lambda k: (form.get(k) or [''])[0].strip()  # noqa: E731
            draft_id = int(one('draft_id')) if one('draft_id').isdigit() else None
            step = int(one('step')) if one('step').isdigit() else 1
            action = one('action')
            try:
                values = project_templates.load(aconn, actor, draft_id)['values'] if draft_id else \
                    project_templates.defaults(aconn, one('template') or 'custom', today())
            except project_templates.DraftError as exc:
                return page(request, aconn, actor, 0, {}, None, error=str(exc))
            if action == 'discard' and draft_id:
                project_templates.discard(aconn, actor, draft_id)
                return RedirectResponse('/admin/projects/wizard', status_code=303)
            values = merge(values, form, step)
            if step == 4 and not values.get('source_path') and values.get('project_id'):
                values['source_path'] = f"projects/{values['project_id']}/harmonogram.xlsx"  # a sensible default, editable in step 5
            if action == 'back':
                draft_id = project_templates.save(aconn, actor, draft_id, max(step - 1, 1), values)
                return page(request, aconn, actor, max(step - 1, 1), values, draft_id)
            error = check(aconn, values, step) if action in ('next', 'create') else ''
            if error:
                draft_id = project_templates.save(aconn, actor, draft_id, step, values)
                return page(request, aconn, actor, step, values, draft_id, error=error)
            if action == 'save':
                draft_id = project_templates.save(aconn, actor, draft_id, step, values)
                return page(request, aconn, actor, step, values, draft_id, message='Zapisano szkic — możesz wrócić do niego później.')
            if action == 'create' and step == len(project_templates.STEPS):
                try:
                    result = project_templates.create(aconn, actor, cfg.root, draft_id, values)
                except control.ControlError as exc:
                    draft_id = project_templates.save(aconn, actor, draft_id, step, values)
                    return page(request, aconn, actor, step, values, draft_id, error=str(exc))
                requested = sum(r['result'] == 'REQUESTED' for r in result['participants'])
                refused = [r for r in result['participants'] if r['result'] == 'REFUSED']
                note = (f' Uczestnicy: {requested} wniosków czeka na drugiego administratora.' if requested else '') + \
                       (f' Nie nadano {len(refused)} ról: ' + '; '.join(r.get('detail', '') for r in refused) if refused else '')
                return RedirectResponse(f"/admin/projects/{quote(result['project_id'])}?created=1&note={quote(note.strip())}", status_code=303)
            nxt = min(step + 1, len(project_templates.STEPS))
            draft_id = project_templates.save(aconn, actor, draft_id, nxt, values)
            return page(request, aconn, actor, nxt, values, draft_id)
