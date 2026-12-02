"""Sprint 10 / ETAP F, G, H: organisation settings, organisation dictionaries and the pilot policies (administrators only,
CSRF on every form, every change audited). The technical administrator still sees no project content (PF-002): the
dictionary impact preview shows counts per project, never records."""
from __future__ import annotations

from urllib.parse import quote

from fastapi import Depends, Request
from fastapi.responses import RedirectResponse, Response

from .. import acl, control, dictionaries, org_settings, ops, reminders
from ..connect import ENUMS, FIELDS_BY_KIND
from ..workflow import ROLES
from . import data, forms


def install(app, cfg, dbs, user_of, render) -> None:
    def admin_of(request: Request, aconn) -> dict:
        user = user_of(request, aconn)
        if user['system_role'] != 'ADMIN':
            control.audit(aconn, user, 'ADMIN_ACCESS_DENIED', target=request.url.path, result='DENIED')
            raise data.Forbidden('admin')
        return user

    def back(path: str, message: str = '', error: str = '') -> RedirectResponse:
        query = f'?message={quote(message)}' if message else f'?error={quote(error)}' if error else ''
        return RedirectResponse(path + query, status_code=303)

    def refresh_logo(aconn) -> None:
        current = org_settings.logo(aconn)
        app.state.org_logo_sha = current[1] if current else None

    with dbs() as (_, aconn):
        refresh_logo(aconn)

    # --- organisation settings ------------------------------------------------------------------------------------

    @app.get('/admin/settings')
    def settings_page(request: Request, message: str = '', error: str = ''):
        with dbs() as (_, aconn):
            admin_of(request, aconn)
            lay = ops.Layout(cfg.home) if cfg.home else None
            backup = None
            if lay and lay.config.exists():
                conf = ops.load_config(lay)
                backup = {'keep': conf['backup_keep'], 'hours': conf['auto_backup_hours']}
            from ..project_templates import TEMPLATES
            return render(request, 'admin_settings.html', {
                'active': 'admin-settings', 'org': control.organization(aconn), 'settings': org_settings.all_settings(aconn),
                'explicit_days': org_settings.explicit(aconn, 'working_days') is not None, 'days': org_settings.DAY_NAMES,
                'templates': TEMPLATES, 'reminders': reminders.settings(aconn), 'backup': backup, 'logo': app.state.org_logo_sha,
                'roles': ROLES, 'departments': control.departments(aconn), 'message': message[:200], 'error': error[:200]})

    @app.post('/admin/settings')
    def settings_save(request: Request, body: bytes = Depends(forms.body_of)):
        with dbs() as (_, aconn):
            actor = admin_of(request, aconn)
            form = forms.parse_form(body, actor, cfg.max_body)
            one = lambda k, d='': (form.get(k) or [d])[0].strip()  # noqa: E731
            section = one('section')
            try:
                if section == 'general':
                    org_settings.set_setting(aconn, actor, 'working_days', [int(d) for d in form.get('working_days', []) if d.isdigit()])
                    org_settings.set_setting(aconn, actor, 'business_max_age_days', int(one('business_max_age_days', '14')))
                    org_settings.set_setting(aconn, actor, 'default_template', one('default_template'))
                    org_settings.set_setting(aconn, actor, 'default_status', one('default_status'))
                elif section == 'reminders':
                    reminders.set_settings(aconn, actor, int(one('before_due_days', '2')), int(one('escalate_after_days', '3')),
                                           int(one('approval_wait_hours', '48')), cfg.security_clock())
                elif section == 'backup':
                    if not cfg.home:
                        raise org_settings.SettingError('Polityka kopii dotyczy trybu LOCAL (katalog danych).')
                    org_settings.set_backup_policy(aconn, actor, ops.Layout(cfg.home), int(one('backup_keep', '10')), int(one('auto_backup_hours', '24')))
                else:
                    raise org_settings.SettingError('Nieznana sekcja ustawień.')
            except (org_settings.SettingError, reminders.ReminderError, ValueError, ops.OpsError) as exc:
                return back('/admin/settings', error=str(exc))
        return back('/admin/settings', message='Zapisano ustawienia (zapisano w historii operacji).')

    @app.post('/admin/settings/logo')
    def logo_upload(request: Request, body: bytes = Depends(forms.body_of)):
        from .connect_views import parse_multipart
        from .. import connect
        with dbs() as (_, aconn):
            actor = admin_of(request, aconn)
            try:
                parts = parse_multipart(request.headers.get('content-type', ''), body)
                from . import auth
                if not auth.same(parts.get('csrf', (None, b''))[1].decode('utf-8', 'replace'), actor['csrf']):
                    raise data.Forbidden('csrf')
                org_settings.set_logo(aconn, actor, parts.get('file', (None, b''))[1])
                refresh_logo(aconn)
            except (connect.ConnectError, org_settings.SettingError) as exc:
                return back('/admin/settings', error=str(exc))
        return back('/admin/settings', message='Zapisano logo organizacji.')

    @app.post('/admin/settings/logo/remove')
    def logo_remove(request: Request, body: bytes = Depends(forms.body_of)):
        with dbs() as (_, aconn):
            actor = admin_of(request, aconn)
            forms.parse_form(body, actor, cfg.max_body)
            org_settings.remove_logo(aconn, actor)
            refresh_logo(aconn)
        return back('/admin/settings', message='Usunięto logo organizacji.')

    @app.get('/org/logo.png')
    def logo_file(request: Request):
        with dbs() as (_, aconn):
            user_of(request, aconn)
            current = org_settings.logo(aconn)
        if not current:
            return Response(status_code=404)
        return Response(current[0], media_type='image/png', headers={'Cache-Control': 'private, max-age=300', 'X-Content-Type-Options': 'nosniff'})

    # --- dictionaries ---------------------------------------------------------------------------------------------

    @app.get('/admin/dictionaries')
    def dictionaries_page(request: Request, draft: int | None = None, message: str = '', error: str = ''):
        with dbs() as (dconn, aconn):
            admin_of(request, aconn)
            all_versions = dictionaries.versions(aconn)
            current = next((v for v in all_versions if v['version'] == draft and v['state'] == 'DRAFT'), None) or \
                next((v for v in all_versions if v['state'] == 'DRAFT'), None)
            conflicts, effect = [], None
            if current:
                _, conflicts = dictionaries.check(aconn, current['content'])
                effect = dictionaries.impact(aconn, dconn, current['content'], cfg.clock())
            return render(request, 'admin_dictionaries.html', {
                'active': 'admin-dictionaries', 'versions': all_versions, 'active_version': dictionaries.active(aconn)['version'], 'draft': current,
                'conflicts': conflicts, 'impact': effect, 'kinds': sorted(FIELDS_BY_KIND), 'fields': FIELDS_BY_KIND,
                'status_kinds': {k: v for (k, f), v in ENUMS.items() if f == 'status'}, 'test_targets': dictionaries.TEST_LABELS,
                'departments': [d['name'] for d in control.departments(aconn, active_only=True)], 'message': message[:200], 'error': error[:300]})

    def dict_action(request, body, fn, success: str):
        with dbs() as (_, aconn):
            actor = admin_of(request, aconn)
            form = forms.parse_form(body, actor, cfg.max_body)
            try:
                version = fn(aconn, actor, form)
            except dictionaries.DictionaryError as exc:
                return back('/admin/dictionaries', error=str(exc))
        return RedirectResponse(f'/admin/dictionaries?draft={version}&message={quote(success)}', status_code=303)

    @app.post('/admin/dictionaries/draft')
    def dict_draft(request: Request, body: bytes = Depends(forms.body_of)):
        def fn(aconn, actor, form):
            base = (form.get('base') or [''])[0]
            return dictionaries.new_draft(aconn, actor, int(base) if base.isdigit() else None, (form.get('comment') or [''])[0])
        return dict_action(request, body, fn, 'Utworzono wersję roboczą słownika.')

    @app.post('/admin/dictionaries/{version}/entry')
    def dict_entry(request: Request, version: int, body: bytes = Depends(forms.body_of)):
        def fn(aconn, actor, form):
            one = lambda k: (form.get(k) or [''])[0].strip()  # noqa: E731
            category = one('category')
            target = one({'headers': 'field', 'statuses': 'status', 'test_results': 'result', 'departments': 'department'}.get(category, 'field'))
            dictionaries.add_entry(aconn, actor, version, category, one('word'), target, one('kind'), one('override') == '1')
            return version
        return dict_action(request, body, fn, 'Dodano wpis do wersji roboczej.')

    @app.post('/admin/dictionaries/{version}/remove')
    def dict_remove(request: Request, version: int, body: bytes = Depends(forms.body_of)):
        def fn(aconn, actor, form):
            dictionaries.remove_entries(aconn, actor, version, form.get('entry', []))
            return version
        return dict_action(request, body, fn, 'Usunięto zaznaczone wpisy.')

    @app.post('/admin/dictionaries/{version}/activate')
    def dict_activate(request: Request, version: int, body: bytes = Depends(forms.body_of)):
        def fn(aconn, actor, form):
            dictionaries.activate(aconn, actor, version)
            return version
        return dict_action(request, body, fn, f'Aktywowano słownik v{version}.')

    # --- policies (shared device-card fields, emergency access) ----------------------------------------------------

    @app.get('/admin/policies')
    def policies_page(request: Request):
        with dbs() as (_, aconn):
            admin_of(request, aconn)
            return render(request, 'admin_policies.html', {
                'active': 'admin-policies', 'relation_fields': acl.RELATION_FIELDS, 'emergency': control.emergency_grants(aconn, active_only=False),
                'default_hours': control.EMERGENCY_DEFAULT_HOURS, 'max_hours': control.EMERGENCY_MAX_HOURS,
                'previous_max': control.EMERGENCY_PREVIOUS_MAX_HOURS})

    # --- Sprint 10 / ETAP J: Diagnostics Center ---------------------------------------------------------------------

    @app.get('/admin/diagnostics')
    def diagnostics_center(request: Request):
        from .. import diagnostics
        with dbs() as (dconn, aconn):
            actor = admin_of(request, aconn)
            view = diagnostics.center(aconn, dconn, cfg, cfg.clock(), actor)
        return render(request, 'admin_diagnostics.html', {'active': 'admin-diagnostics', 'view': view})

    @app.post('/admin/diagnostics/upgrade')
    def diagnostics_upgrade(request: Request, body: bytes = Depends(forms.body_of)):
        """0.3.0: the administrator's decision about an installed upgrade — confirm, roll back, or decide later."""
        from .. import diagnostics, ops
        with dbs() as (dconn, aconn):
            actor = admin_of(request, aconn)
            form = forms.parse_form(body, actor, cfg.max_body)
            action = (form.get('action') or [''])[0]
            lay = ops.Layout(cfg.home) if cfg.home else None
            install = cfg.install_dir or ops.install_dir()
            message, error = '', ''
            try:
                if lay is None:
                    raise ops.OpsError('Aktualizacje dotyczą instalacji LOCAL z instalatora.')
                if action == 'confirm':
                    entry = ops.confirm_upgrade(lay, install, actor['username'])
                    control.audit(aconn, actor, 'UPGRADE_CONFIRMED', target=entry['version'], new={'previous': entry['previous']})
                    message = (f"Aktualizacja do {entry['version']} zatwierdzona. Poprzednia wersja programu została usunięta; "
                               'kopie PRE_UPGRADE pozostają w katalogu kopii.')
                elif action == 'rollback':
                    if (form.get('acknowledge') or [''])[0] != '1':
                        raise ops.OpsError('Zaznacz, że rozumiesz skutki wycofania (utrata zmian wprowadzonych po aktualizacji).')
                    req = ops.request_rollback(lay, install, actor['username'])
                    control.audit(aconn, actor, 'UPGRADE_ROLLBACK_REQUESTED', target=req['from'], new={'to': req['to'], 'pre_upgrade': req['pre_upgrade']})
                    message = (f"Wycofanie do {req['to']} rozpoczęte. Launcher zamknie się sam, aplikacja zostanie zatrzymana, bieżące dane trafią do "
                               f"kopii PRE_ROLLBACK, a dane sprzed aktualizacji zostaną przywrócone. Za 1–2 minuty uruchom ProjectFlow AI ponownie. "
                               f"Dziennik: {req['log']}")
                elif action == 'later':
                    message = 'Decyzję odłożono — aktualizacja pozostaje do zatwierdzenia lub wycofania w tym miejscu.'
                else:
                    raise ops.OpsError('Nieznana operacja.')
            except ops.OpsError as exc:
                error = str(exc)
                control.audit(aconn, actor, 'UPGRADE_DECISION_REFUSED', target=action[:20], new={'reason': error[:300]}, result='DENIED')
            view = diagnostics.center(aconn, dconn, cfg, cfg.clock(), actor)
        return render(request, 'admin_diagnostics.html', {'active': 'admin-diagnostics', 'view': view, 'upgrade_message': message,
                                                          'upgrade_error': error}, 400 if error else 200)

    @app.get('/admin/diagnostics/package')
    def diagnostics_preview(request: Request):
        """The exact content of the package, shown BEFORE anything is exported."""
        import json as _json
        from .. import diagnostics
        with dbs() as (dconn, aconn):
            actor = admin_of(request, aconn)
            content = diagnostics.package_content(aconn, dconn, cfg, cfg.clock(), actor)
        return render(request, 'admin_diagnostics_package.html', {'active': 'admin-diagnostics', 'content': content,
                                                                   'pretty': _json.dumps({k: v for k, v in content.items() if k != 'log_excerpt'},
                                                                                         indent=2, ensure_ascii=False)})

    @app.post('/admin/diagnostics/package')
    def diagnostics_export(request: Request, body: bytes = Depends(forms.body_of)):
        from .. import diagnostics
        with dbs() as (dconn, aconn):
            actor = admin_of(request, aconn)
            forms.parse_form(body, actor, cfg.max_body)
            content = diagnostics.package_content(aconn, dconn, cfg, cfg.clock(), actor)
            control.audit(aconn, actor, 'DIAGNOSTIC_PACKAGE_EXPORTED', new={'sections': sorted(content), 'log_lines': len(content['log_excerpt'])})
        name = f"projectflow-diagnostyka-{content['generated_at'].replace(':', '').replace('-', '')}.zip"
        return Response(diagnostics.package_zip(content), media_type='application/zip',
                        headers={'Content-Disposition': f'attachment; filename="{name}"'})
