"""ProjectFlow Connect web views (docs/CONNECT.md). Administration of sources, the 10-step import wizard, mapping
templates and relations require system role ADMIN and the session CSRF token. Wizard state travels in the form but
is re-validated on every step, and the final import is bound to the previewed file hash and mapping hash.
Device cards are a project view under the regular backend ACL."""
from __future__ import annotations

import json
from email.parser import BytesParser
from email.policy import HTTP
from urllib.parse import quote

from fastapi import Depends, Request
from fastapi.responses import RedirectResponse

from .. import acl, connect, control, maintenance, reports, source_io, store
from ..core import MAX_FILE
from . import auth, data, forms

STEPS = ('Projekt', 'Typ źródła', 'Plik', 'Arkusz', 'Wiersz nagłówków', 'Kolumny i identyfikator', 'Typy i pola wymagane',
         'Normalizacja statusów', 'Podgląd i walidacja', 'Zatwierdzenie importu')
MAX_PARTS = 4


def parse_multipart(content_type: str, body: bytes) -> dict[str, tuple[str | None, bytes]]:
    """Minimal multipart/form-data reader (stdlib only, no extra dependency); at most MAX_PARTS parts."""
    if not content_type.lower().startswith('multipart/form-data') or 'boundary=' not in content_type:
        raise connect.ConnectError('Oczekiwano formularza z plikiem (multipart/form-data).')
    msg = BytesParser(policy=HTTP).parsebytes(b'Content-Type: ' + content_type.encode('latin-1') + b'\r\n\r\n' + body)
    if not msg.is_multipart():
        raise connect.ConnectError('Niepoprawny formularz przesyłania pliku.')
    parts = list(msg.iter_parts())
    if len(parts) > MAX_PARTS:
        raise connect.ConnectError('Zbyt wiele pól formularza.')
    out = {}
    for part in parts:
        name = part.get_param('name', header='content-disposition')
        if name:
            out[str(name)] = (part.get_filename(), part.get_payload(decode=True) or b'')
    return out


LOCATION_KEYS = ('location_kind', 'root_id', 'relative', 'drive_id', 'item_id', 'item_path', 'refresh_minutes')


def install(app, cfg, dbs, user_of, render, read_form, one, admin_of) -> None:
    def now_and_day():
        now = cfg.clock()
        return now, reports.warsaw(now).date()

    def entry_of(pid: str) -> dict | None:
        return next((e for e in data.registry_projects(cfg.root) if e['project_id'] == pid), None)

    def workflow_of(pid: str) -> dict | None:
        return (entry_of(pid) or {}).get('workflow')

    def project_of(aconn, pid: str) -> dict:
        project = next((p for p in control.projects(aconn) if p['project_id'] == pid), None)
        if project is None:
            raise control.ControlError('Nie znaleziono projektu.')
        return project

    def source_rows(dconn, project: dict) -> list[dict]:
        now, today = now_and_day()
        max_age = reports.thresholds_for(workflow_of(project['project_id']) or {})['source_max_age_days'] \
            if project['status'] != 'ARCHIVED' else 0
        rows = []
        for s in project['sources']:
            status = reports.source_status(dconn, project['project_id'], connect.engine_id(s), today, max_age, reports.utc_text(now))
            rows.append({**s, 'status': status['status'], 'error_code': status['error_code'],
                         'last_valid_as_of': status['last_valid_as_of'], 'mapped': bool(s['config']) or s['is_primary']})
        return rows

    def with_deferrals(aconn, rows: list[dict]) -> list[dict]:
        for r in rows:
            fetch = source_io.status(aconn, r['source_id']) or {}
            r['deferred'] = fetch.get('code') or '' if fetch.get('outcome') == 'DEFERRED' and r['status'] == 'AVAILABLE' else ''
        return rows

    # --- source manager (C1) ---

    def sources_page(request, dconn, aconn, pid: str, status: int = 200, **extra):
        connect.recover_imports(dconn, aconn)  # C02: finish or release interrupted imports
        connect.cleanup(aconn, cfg.root, cfg.security_clock())  # C03: expired previews, orphan upload copies
        project = project_of(aconn, pid)
        return render(request, 'sources.html', {
            'active': 'admin-sources', 'project': project, 'rows': with_deferrals(aconn, source_rows(dconn, project)),
            'relations': connect.relations(aconn, pid), 'types': list(connect.KIND_BY_TYPE), 'roots': source_io.roots(aconn, active_only=True),
            'departments': control.departments(aconn, active_only=True), **extra}, 400 if extra.get('error') else status)

    @app.get('/admin/sources')
    def admin_sources(request: Request, project: str = ''):
        with dbs() as (dconn, aconn):
            admin_of(request, aconn)
            if project:
                return sources_page(request, dconn, aconn, project[:32])
            projects = [p for p in control.projects(aconn) if p['status'] != 'ARCHIVED']
            return render(request, 'sources_index.html', {'active': 'admin-sources', 'projects': projects})

    @app.post('/admin/sources')
    async def admin_source_create(request: Request):
        with dbs() as (dconn, aconn):
            actor = admin_of(request, aconn)
            form = await read_form(request, actor)
            pid = one(form, 'project_id')[:32]
            try:
                sid = connect.add_source(aconn, actor, cfg.root, pid, {k: one(form, k) for k in ('type', 'name', 'owner', 'path', 'priority', *LOCATION_KEYS)})
            except (connect.ConnectError, control.ControlError) as exc:
                return sources_page(request, dconn, aconn, pid, error=str(exc))
        return RedirectResponse(f'/admin/sources/{quote(sid, safe="")}', status_code=303)

    def source_page(request, dconn, aconn, sid: str, **extra):
        src = connect.source(aconn, sid)
        project = project_of(aconn, src['project_id'])
        operator = control.source_operator(aconn, user_of(request, aconn), src['project_id'])
        row = next(r for r in source_rows(dconn, project) if r['source_id'] == sid)
        checks = [dict(zip(('checked_at', 'outcome', 'error_code', 'recovered'), r)) for r in dconn.execute(
            'SELECT checked_at, outcome, error_code, recovered FROM source_checks WHERE project_id = ? AND source_id = ? '
            'ORDER BY id DESC LIMIT 20', (src['project_id'], connect.engine_id(src)))]
        fetch = source_io.status(aconn, sid)
        if fetch and not operator:  # PF-002: details may name sheets/columns of the file; the code says what happened
            fetch = {**fetch, 'detail': source_io.CODES.get(fetch.get('code') or '', '')}
        live = {'fetch': fetch, 'location_text': source_io.describe(aconn, src), 'roots': source_io.roots(aconn, active_only=True),
                'codes': source_io.CODES, 'io_access': source_io.access(aconn, src)}  # not 'access': that is the project of the page (tabs)
        return render(request, 'source.html', {'active': 'admin-sources', 'project': project, 'src': {**row, **{k: src[k] for k in (
                                                   'location_kind', 'location', 'refresh_minutes', 'monitored')}}, 'checks': checks, **live,
                                               'departments': control.departments(aconn, active_only=True), 'operator': operator, **extra},
                      400 if extra.get('error') else 200)

    @app.get('/admin/sources/{sid}')
    def admin_source(request: Request, sid: str):
        with dbs() as (dconn, aconn):
            admin_of(request, aconn)
            try:
                return source_page(request, dconn, aconn, sid)
            except connect.ConnectError as exc:
                raise control.ControlError(str(exc)) from exc

    @app.post('/admin/sources/{sid}')
    async def admin_source_update(request: Request, sid: str):
        with dbs() as (dconn, aconn):
            actor = admin_of(request, aconn)
            form = await read_form(request, actor)
            try:
                connect.update_source(aconn, actor, cfg.root, sid, {k: one(form, k) for k in ('name', 'owner', 'path', 'priority', 'active', *LOCATION_KEYS)})
                return source_page(request, dconn, aconn, sid, message='Zapisano ustawienia źródła.')
            except (connect.ConnectError, control.ControlError) as exc:
                return source_page(request, dconn, aconn, sid, error=str(exc))

    def refresh(dconn, aconn, actor, src: dict) -> str:
        now, today = now_and_day()
        if src['is_primary']:
            result = source_io.refresh_primary(aconn, dconn, cfg.root, src, today, now, entry_of(src['project_id']))
            connect.detect_consolidated(dconn, entry_of(src['project_id']), now)  # C09: readiness across sources
            outcome, code = result.get('outcome'), result.get('error_code')
        else:
            if not src['monitored'] or not src['config']:
                raise connect.ConnectError(f'{src["name"]}: brak lokalizacji pliku lub zatwierdzonego mapowania — użyj kreatora importu.')
            result = source_io.refresh(aconn, dconn, cfg.root, src, today, now, workflow_of(src['project_id']), entry_of(src['project_id']))
            outcome, code = result['outcome'], result.get('error_code')
            if result.get('detail') and not code:  # a note on success (e.g. opened in Excel); error details: source page
                code = result['detail']
        maintenance.run_once(aconn, dconn, now, {src['project_id']})  # handoff cases etc. of THIS project only
        control.audit(aconn, actor, 'SOURCE_REFRESHED', project_id=src['project_id'], target=src['source_id'],
                      new={'outcome': outcome, 'error_code': code})
        return f'{src["name"]}: {outcome}' + (f' ({code})' if code else '')

    @app.post('/admin/sources/{sid}/verify-access')
    def admin_source_verify(request: Request, sid: str, body: bytes = Depends(forms.body_of)):
        """L06: verify access to the site, the library and the file of a SharePoint source (administrator, CSRF, audited)."""
        with dbs() as (dconn, aconn):
            actor = admin_of(request, aconn)
            forms.parse_form(body, actor)
            try:
                result = source_io.verify_access(aconn, actor, sid, cfg.security_clock())
                return source_page(request, dconn, aconn, sid, message=f"Weryfikacja dostępu: {result['label']}.")
            except source_io.SourceError as exc:
                return source_page(request, dconn, aconn, sid, error=exc.message)

    @app.post('/admin/sources/{sid}/refresh')
    def admin_source_refresh(request: Request, sid: str, body: bytes = Depends(forms.body_of)):
        with dbs() as (dconn, aconn):
            actor = admin_of(request, aconn)
            forms.parse_form(body, actor)
            try:
                return source_page(request, dconn, aconn, sid, message=refresh(dconn, aconn, actor, connect.source(aconn, sid)))
            except connect.ConnectError as exc:
                return source_page(request, dconn, aconn, sid, error=str(exc))

    @app.post('/admin/projects/{pid}/refresh')
    def admin_project_refresh(request: Request, pid: str, body: bytes = Depends(forms.body_of)):
        with dbs() as (dconn, aconn):
            actor = admin_of(request, aconn)
            forms.parse_form(body, actor)
            results = []
            for src in project_of(aconn, pid)['sources']:
                if src['active'] and (src['is_primary'] or (src['monitored'] and src['config'])):
                    results.append(refresh(dconn, aconn, actor, src))
            return sources_page(request, dconn, aconn, pid, message='Odświeżono: ' + ('; '.join(results) or 'brak źródeł monitorowanych'))

    # --- live source locations (Sprint 08 / ETAP D): approved folders and Microsoft Graph ---
    def locations_page(request, aconn, status: int = 200, **extra):
        return render(request, 'admin_locations.html', {'active': 'admin-locations', 'roots': source_io.roots(aconn),
                                                         'graph': source_io.graph_settings(aconn), 'graph_state': source_io.graph_state(aconn),
                                                         **extra}, 400 if extra.get('error') else status)

    @app.get('/admin/source-locations')
    def admin_locations(request: Request):
        with dbs() as (_, aconn):
            admin_of(request, aconn)
            return locations_page(request, aconn)

    @app.post('/admin/source-locations/roots')
    async def admin_root_add(request: Request):
        with dbs() as (_, aconn):
            actor = admin_of(request, aconn)
            form = await read_form(request, actor)
            try:
                source_io.add_root(aconn, actor, cfg.root, one(form, 'name'), one(form, 'path'), cfg.security_clock())
            except source_io.SourceError as exc:
                return locations_page(request, aconn, error=exc.message)
            return locations_page(request, aconn, message='Dodano zatwierdzony folder.')

    @app.post('/admin/source-locations/roots/{root_id}/toggle')
    async def admin_root_toggle(request: Request, root_id: int):
        with dbs() as (_, aconn):
            actor = admin_of(request, aconn)
            form = await read_form(request, actor)
            try:
                source_io.set_root_active(aconn, actor, root_id, one(form, 'active') == '1')
            except source_io.SourceError as exc:
                return locations_page(request, aconn, error=exc.message)
            return locations_page(request, aconn, message='Zmieniono stan folderu.')

    @app.post('/admin/source-locations/graph')
    async def admin_graph_save(request: Request):
        with dbs() as (_, aconn):
            actor = admin_of(request, aconn)
            form = await read_form(request, actor)
            try:
                source_io.save_graph(aconn, actor, {k: one(form, k) for k in ('tenant_id', 'client_id', 'enabled')}, cfg.security_clock())
            except source_io.SourceError as exc:
                return locations_page(request, aconn, error=exc.message)
            return locations_page(request, aconn, message='Zapisano konfigurację Microsoft Graph.')

    @app.post('/admin/source-locations/graph/test')
    def admin_graph_test(request: Request, body: bytes = Depends(forms.body_of)):
        with dbs() as (_, aconn):
            actor = admin_of(request, aconn)
            forms.parse_form(body, actor)
            state = source_io.test_graph(aconn, actor, cfg.security_clock())
            return locations_page(request, aconn, message=f"Test połączenia: {state['state']}.")

    # --- relations (C5) ---

    @app.post('/admin/projects/{pid}/relations')
    async def admin_relation_create(request: Request, pid: str):
        with dbs() as (dconn, aconn):
            actor = admin_of(request, aconn)
            form = await read_form(request, actor)
            try:
                if one(form, 'relation_id'):
                    connect.set_relation_active(aconn, actor, pid, int(one(form, 'relation_id')), one(form, 'active') == '1')
                    return sources_page(request, dconn, aconn, pid, message='Zmieniono stan relacji.')
                connect.add_relation(aconn, actor, pid, {k: one(form, k) for k in ('name', 'cardinality', 'from_source', 'from_field',
                                                                                    'to_source', 'to_field')})
                return sources_page(request, dconn, aconn, pid, message='Dodano relację.')
            except (connect.ConnectError, control.ControlError, ValueError) as exc:
                return sources_page(request, dconn, aconn, pid, error=str(exc) or 'Nieprawidłowe dane relacji.')

    # --- import wizard (C2/C3/C7) ---

    def wizard(request, aconn, src: dict, step: int, state: dict, status: int = 200, **extra):
        return render(request, 'import.html', {'active': 'admin-sources', 'src': src, 'project': project_of(aconn, src['project_id']),
                                               'steps': STEPS, 'step': step, 'state': state,
                                               'state_json': json.dumps(state.get('config') or {}, ensure_ascii=False),
                                               'templates': connect.templates(aconn, src['type']), **extra},
                      400 if extra.get('error') else status)

    def editable(aconn, sid: str) -> dict:
        src = connect.source(aconn, sid)
        if src['is_primary'] or src['type'] not in connect.KIND_BY_TYPE:
            raise control.ControlError('Źródło główne (Tasks) czyta kontrakt arkusza P00/P02 — kreator dotyczy źródeł dodatkowych.')
        if not src['active']:
            raise control.ControlError('Źródło jest wyłączone.')
        return src

    @app.get('/admin/sources/{sid}/import')
    def import_start(request: Request, sid: str):
        with dbs() as (_, aconn):
            actor = admin_of(request, aconn)
            try:
                src = editable(aconn, sid)
            except connect.ConnectError as exc:
                raise control.ControlError(str(exc)) from exc
            control.require_source_operator(aconn, actor, src['project_id'])  # PF-002: content only for the data operator
            return wizard(request, aconn, src, 3, {})

    def org_dictionary(aconn) -> dict:
        from .. import dictionaries
        return dictionaries.active(aconn)['content']

    def simple_step(request, aconn, src, state, proposal, chosen=None, error=''):
        """Sprint 09 / ETAP E: one screen — proposed sheet, header row and mapping with confidence; the user confirms."""
        chosen = chosen if chosen is not None else {c['header']: c['field'] for c in proposal['columns']}
        return render(request, 'import_simple.html', {'active': 'admin-sources', 'src': src, 'project': project_of(aconn, src['project_id']),
                                                      'state': state, 'proposal': proposal, 'chosen': chosen, 'levels': connect.CONFIDENCE,
                                                      'error': error}, 400 if error else 200)

    def after_upload(request, aconn, src, raw: bytes, mode: str = 'advanced'):
        sha = connect.store_upload(cfg.root, src['project_id'], raw)
        if mode == 'simple':
            return simple_step(request, aconn, src, {'sha': sha, 'config': {}}, connect.propose(raw, src['type'], src['config'], org_dictionary(aconn)))
        names = connect.sheets(raw)
        current = src['config'].get('sheet')
        return wizard(request, aconn, src, 4, {'sha': sha, 'sheets': names,
                                               'config': {'sheet': current if current in names else names[0],
                                                          'header_row': src['config'].get('header_row', 1)}})

    @app.post('/admin/sources/{sid}/import/upload')
    def import_upload(request: Request, sid: str, body: bytes = Depends(forms.body_of)):
        with dbs() as (_, aconn):
            actor = admin_of(request, aconn)
            src = editable(aconn, sid)
            control.require_source_operator(aconn, actor, src['project_id'])  # PF-002, before reading the file
            try:
                if len(body) > cfg.max_upload:
                    raise connect.ConnectError('Plik jest większy niż dopuszczalne 5 MB.')
                parts = parse_multipart(request.headers.get('content-type', ''), body)
                if not auth.same(parts.get('csrf', (None, b''))[1].decode('utf-8', 'replace'), actor['csrf']):
                    raise data.Forbidden('csrf')
                filename, raw = parts.get('file', (None, b''))
                if not filename or not filename.lower().endswith('.xlsx') or not raw:
                    raise connect.ConnectError('Wybierz plik .xlsx.')
                return after_upload(request, aconn, src, raw, parts.get('mode', (None, b'advanced'))[1].decode('utf-8', 'replace'))
            except connect.ConnectError as exc:
                return wizard(request, aconn, src, 3, {}, error=str(exc))

    @app.post('/admin/sources/{sid}/import')
    def import_step(request: Request, sid: str, body: bytes = Depends(forms.body_of)):
        with dbs() as (dconn, aconn):
            actor = admin_of(request, aconn)
            form = forms.parse_form(body, actor)
            src = editable(aconn, sid)
            control.require_source_operator(aconn, actor, src['project_id'])  # PF-002: every step, also refresh/resume
            step = int(one(form, 'step', '3')) if one(form, 'step', '3').isdigit() else 3
            try:
                if one(form, 'action') == 'monitored':
                    return after_upload(request, aconn, src, connect.read_monitored(cfg.root, src), one(form, 'mode', 'advanced'))
                return import_advance(request, dconn, aconn, actor, src, step, form)
            except FileNotFoundError:
                return wizard(request, aconn, src, 3, {}, error='Plik monitorowany jest niedostępny.')
            except (connect.ConnectError, control.ControlError) as exc:
                return wizard(request, aconn, src, 3, {}, error=str(exc))
            except (TypeError, AttributeError, KeyError, ValueError):  # tampered wizard state: fail closed
                return wizard(request, aconn, src, 3, {}, error='Uszkodzony stan kreatora — zacznij od nowa.')

    def import_advance(request, dconn, aconn, actor, src, step, form):
        try:
            config = json.loads(one(form, 'config', '{}'))
            if not isinstance(config, dict):
                raise ValueError
        except ValueError as exc:
            raise connect.ConnectError('Uszkodzony stan kreatora — zacznij od nowa.') from exc
        sha = one(form, 'sha')
        raw = connect.read_upload(cfg.root, src['project_id'], sha)
        state = {'sha': sha, 'config': config}
        back = one(form, 'action') == 'back'
        if step == 20:  # simple mode: the confirmed proposal (rebuilt from the stored file, never taken from the form)
            proposal = connect.propose(raw, src['type'], src['config'], org_dictionary(aconn))
            if one(form, 'action') == 'advanced':
                return wizard(request, aconn, src, 4, {'sha': sha, 'sheets': connect.sheets(raw),
                                                       'config': {'sheet': proposal['sheet'], 'header_row': proposal['header_row']}})
            allowed = set(proposal['fields']) | {c['field'] for c in proposal['columns'] if c['level'] == 'APPROVED'}
            chosen = {c['header']: one(form, f'field__{i}') for i, c in enumerate(proposal['columns'])}
            if any(f and f not in allowed for f in chosen.values()):
                return simple_step(request, aconn, src, state, proposal, chosen, error='Wybierz pole z listy (inne nazwy pól — tryb zaawansowany).')
            if one(form, 'confirm') != '1':
                return simple_step(request, aconn, src, state, proposal, chosen, error='Potwierdź, że sprawdziłeś propozycję mapowania.')
            config = connect.config_from_proposal(proposal, chosen, one(form, 'key'))
            try:
                connect.validate_config(config, src['type'])
            except connect.ConnectError as exc:
                return simple_step(request, aconn, src, state, proposal, chosen, error=str(exc))
            state['config'] = config
            return preview_step(request, dconn, aconn, src, raw, state, message='Tryb prosty: sprawdź podgląd, a potem zatwierdź import.')
        if step == 4:  # sheet chosen -> header row
            if back:
                return wizard(request, aconn, src, 3, {})
            names = connect.sheets(raw)
            if one(form, 'sheet') not in names:
                raise connect.ConnectError('Wybierz arkusz z listy.')
            config['sheet'] = one(form, 'sheet')
            return header_step(request, aconn, src, raw, state, config.get('header_row', 1))
        if step == 5:  # header row chosen -> columns
            try:
                header_row = int(one(form, 'header_row', '1'))
            except ValueError as exc:
                raise connect.ConnectError('Wiersz nagłówków musi być liczbą.') from exc
            if back:
                return wizard(request, aconn, src, 4, {**state, 'sheets': connect.sheets(raw)})
            if one(form, 'action') == 'refresh':
                return header_step(request, aconn, src, raw, state, header_row)
            headers, _, _ = connect.preview_table(raw, config['sheet'], header_row)
            config['header_row'] = header_row
            return columns_step(request, aconn, src, headers, state)
        headers, rows, total = connect.preview_table(raw, config.get('sheet', ''), int(config.get('header_row', 1)))
        if step == 6:  # field names + business key -> types
            if back:
                return header_step(request, aconn, src, raw, state, config['header_row'])
            if one(form, 'action') == 'template':
                tpl = next((t for t in connect.templates(aconn, src['type']) if str(t['id']) == one(form, 'template_id')), None)
                if tpl is None:
                    return columns_step(request, aconn, src, headers, state, error='Wybierz szablon.')
                return columns_step(request, aconn, src, headers, state, template=tpl['config'],
                                    message=f'Zastosowano szablon {tpl["name"]} v{tpl["version"]} — sprawdź propozycję.')
            old = config.get('columns') or {}
            columns = {}
            for i, h in enumerate(headers):
                field = one(form, f'field__{i}').strip()
                if h and field:
                    columns[h] = {'field': field, 'type': old.get(h, {}).get('type', 'text'), 'required': old.get(h, {}).get('required', False)}
            config.update(columns=columns, key=one(form, 'key').strip())
            try:
                connect.validate_config(config, src['type'])
            except connect.ConnectError as exc:
                return columns_step(request, aconn, src, headers, state, error=str(exc))
            return wizard(request, aconn, src, 7, state, headers=headers)
        if step == 7:  # types + required -> status normalisation
            if back:
                return columns_step(request, aconn, src, headers, state)
            for i, h in enumerate(headers):
                if h in config.get('columns', {}):
                    config['columns'][h].update(type=one(form, f'type__{i}', 'text'), required=one(form, f'required__{i}') == '1')
            try:
                connect.validate_config(config, src['type'])
            except connect.ConnectError as exc:
                return wizard(request, aconn, src, 7, state, headers=headers, error=str(exc))
            return status_step(request, aconn, src, raw, state)
        if step == 8:  # status map -> preview
            if back:
                return wizard(request, aconn, src, 7, state, headers=headers)
            status_map = {one(form, f'status_from__{i}'): one(form, f'status_to__{i}').strip() for i in range(200)
                          if one(form, f'status_from__{i}') and one(form, f'status_to__{i}').strip()}
            config['status_map'] = status_map
            return preview_step(request, dconn, aconn, src, raw, state)
        if step == 9:  # optional template save -> confirmation
            if back:
                return status_step(request, aconn, src, raw, state)
            if one(form, 'action') == 'save_template':
                try:
                    version = connect.save_template(aconn, actor, one(form, 'template_name'), src['type'], config)
                except connect.ConnectError as exc:
                    return preview_step(request, dconn, aconn, src, raw, state, error=str(exc))
                return preview_step(request, dconn, aconn, src, raw, state, message=f'Zapisano szablon w wersji v{version}.')
            summary = connect.preview(dconn, aconn, src, raw, config, cfg.clock(), actor=actor, security_now=cfg.security_clock())
            return wizard(request, aconn, src, 10, state, summary=summary)
        if step == 10:  # approve -> import
            if back:
                return preview_step(request, dconn, aconn, src, raw, state)
            now, today = now_and_day()
            try:
                result = connect.commit(dconn, aconn, cfg.root, src, one(form, 'token'), raw, actor, today, now,
                                        workflow_of(src['project_id']), entry_of(src['project_id']), cfg.security_clock())
            except connect.ConnectError as exc:
                return preview_step(request, dconn, aconn, src, raw, state, error=str(exc))
            maintenance.run_once(aconn, dconn, now, {src['project_id']})
            return source_page(request, dconn, aconn, src['source_id'],
                               message=f'Zaimportowano: {result["outcome"]} (snapshot {result["snapshot_id"]}).')
        raise connect.ConnectError('Nieznany krok kreatora.')

    def header_step(request, aconn, src, raw, state, header_row):
        config = state['config']
        try:
            headers, rows, total = connect.preview_table(raw, config['sheet'], int(header_row))
            error = ''
        except connect.ConnectError as exc:
            headers, rows, total, error = [], [], 0, str(exc)
        config['header_row'] = int(header_row)
        return wizard(request, aconn, src, 5, state, headers=headers, rows=rows, total=total, error=error)

    def columns_step(request, aconn, src, headers, state, template=None, message='', error=''):
        base = template or (state['config'] if state['config'].get('columns') else src['config'])
        suggestions = connect.suggest(headers, base)
        key = (template or {}).get('key') or state['config'].get('key') or src['config'].get('key', '')
        if template:
            state['config'].update(columns={h: spec for h, spec in template.get('columns', {}).items() if h in headers},
                                   status_map=template.get('status_map', {}))
        return wizard(request, aconn, src, 6, state, headers=headers, suggestions=suggestions, key=key,
                      required=connect.REQUIRED_FIELDS.get(connect.KIND_BY_TYPE[src['type']], ()), message=message, error=error)

    def status_step(request, aconn, src, raw, state):
        config = state['config']
        column = next((h for h, spec in config['columns'].items() if spec['field'] == 'status'), None)
        values = []
        if column:
            headers, rows = connect.table(raw, config['sheet'], int(config['header_row']))
            index = [h.casefold() for h in headers].index(column.casefold())
            values = sorted({connect._text(r[index]) for _, r in rows if index < len(r) and connect._text(r[index])})[:200]
        allowed = connect.ENUMS.get((connect.KIND_BY_TYPE[src['type']], 'status'), ())
        return wizard(request, aconn, src, 8, state, status_values=values, allowed=allowed, column=column)

    def preview_step(request, dconn, aconn, src, raw, state, message='', error=''):
        cfg_ok = connect.validate_config(state['config'], src['type'])
        entities, errors = connect.parse(raw, cfg_ok, src.get('owner') or '')
        return wizard(request, aconn, src, 9, state, checked={'valid': len(entities), 'errors': errors[:50], 'invalid': len(errors),
                                                               'sample': [{'key': k, **f} for _, k, _, f in entities[:10]]},
                      message=message, error=error)

    # --- mapping templates (C4) ---

    @app.get('/admin/templates')
    def admin_templates(request: Request):
        with dbs() as (_, aconn):
            admin_of(request, aconn)
            return render(request, 'mapping_templates.html', {'active': 'admin-templates', 'templates': connect.templates(aconn)})

    # --- device cards: project view under the backend ACL ---

    @app.get('/p/{pid}/cards')
    def cards(request: Request, pid: str):
        with dbs() as (dconn, aconn):
            user = user_of(request, aconn)
            access = data.access_for(user, pid, cfg.root)
            src = data.snapshot(dconn, access, cfg.clock())[0]
            # PF-006: the shared rule record by record (acl.project_cards), not a whole-card filter
            view = connect.device_cards(dconn, aconn, access.entry, reports.utc_text(cfg.clock()),
                                        scope=acl.scope_for(access.entry, access.role))
        return render(request, 'cards.html', {'access': access, 'active': 'cards', 'source': src, 'view': view})
