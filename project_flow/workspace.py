"""Sprint 09: the engineering workspace — role dashboards, FAT/SAT, the change register and the materials view — as
pure functions over ONE authorised projection of the consolidated project model.

Rules (docs/SPRINT_09.md):
- every value shown comes from `acl.filter_state(state, scope)` (the coordinator: the full state) or from device cards
  projected by `acl.project_cards` (the PF-006 shared-field exception); nothing is computed on the unfiltered state for a
  department role;
- a role dashboard is a list of panels (configuration), not a separate engine; panels of all roles share the helpers;
- every item says where it comes from: `origin` = a source of the project (fact) or `system` with the rule that derived
  it (inference), and carries a link to the record, case or source behind it;
- nothing is generated: a missing value stays missing (\"brak danych\"), an unrecognised test result is shown verbatim.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import date
from urllib.parse import quote

from . import acl, reports
from .web.i18n import change_text, t as label

PM = 'PROJECT_MANAGER'
OPEN_HANDOFF = ('PENDING', 'READY', 'REJECTED')
CLOSED_CHANGE = ('IMPLEMENTED', 'REJECTED')
MATERIAL_REASONS = {'SHORTAGE': 'brak materiału', 'ETA_PASSED': 'termin dostawy minął', 'ETA_AFTER_TASK_DUE': 'dostawa po terminie zadania',
                    'ETA_UNKNOWN': 'brak terminu dostawy'}

# --- FAT/SAT: deterministic classification of the source's result text (PL/EN); unknown text is NEVER guessed ------
TEST_STATES = {'PASSED': 'Zaliczony', 'FAILED': 'Niezaliczony', 'BLOCKED': 'Zablokowany', 'NOT_RUN': 'Nieprzeprowadzony',
               'NO_DATA': 'Brak danych', 'UNRECOGNISED': 'Wynik nierozpoznany'}
TEST_WORDS = {
    'PASSED': ('ok', 'zaliczony', 'zaliczone', 'zaliczono', 'pozytywny', 'pozytywnie', 'wynik pozytywny', 'pass', 'passed',
               'zaakceptowany', 'accepted', 'odebrany'),
    'FAILED': ('nok', 'n/ok', 'niezaliczony', 'niezaliczone', 'negatywny', 'negatywnie', 'wynik negatywny', 'fail', 'failed',
               'odrzucony', 'rejected'),
    'BLOCKED': ('zablokowany', 'zablokowane', 'blocked', 'wstrzymany', 'wstrzymane', 'on hold'),
    'NOT_RUN': ('oczekuje', 'oczekujący', 'planowany', 'zaplanowany', 'do wykonania', 'nie wykonano', 'niewykonany', 'todo',
                'to do', 'planned', 'pending', 'open', 'otwarty', 'w toku', 'in progress', 'not run', 'not started'),
}
_TEST_LOOKUP = {w: state for state, words in TEST_WORDS.items() for w in words}
# optional columns of a test list, recognised by their mapped field name (shown only when the source has them)
TEST_EXTRA = {'performed_by': ('performed_by', 'executor', 'tester', 'wykonawca'),
              'executed_date': ('executed_date', 'test_date', 'performed_at', 'data_wykonania'),
              'remarks': ('remarks', 'notes', 'comment', 'uwagi'),
              'protocol': ('protocol', 'protocol_no', 'report_no', 'protokol'),
              'nonconformity': ('nonconformity', 'nonconformities', 'ncr', 'niezgodnosci')}


def test_state(value, extra: dict | None = None) -> str:
    """`extra`: the ACTIVE organisation dictionary (dictionaries.test_words) — validated against these built-ins."""
    text = re.sub(r'\s+', ' ', str(value or '')).strip().casefold().rstrip('.!;:')
    if not text:
        return 'NO_DATA'
    if extra and text in extra:
        return extra[text]
    return _TEST_LOOKUP.get(text, 'UNRECOGNISED')


@dataclass
class Workspace:
    """Everything one page needs, computed once per request (PF-008)."""
    project_id: str
    role: str | None
    scope: acl.Scope
    today: date
    state: dict                     # the authorised projection
    origin: dict                    # (kind, key) -> source id
    source_names: dict              # source id -> human name
    sources: list                   # primary + additional sources (status dicts)
    events: list = field(default_factory=list)   # visible change events, newest first
    cards: list = field(default_factory=list)    # device cards (projected for a department role)
    report: dict = field(default_factory=dict)   # sections of the role's report (reports.build)
    cases: list = field(default_factory=list)    # approval cases the user can decide in this project
    mail: list = field(default_factory=list)     # correspondence of this project waiting for a reaction (coordinator)
    seen_event: int | None = None   # last change event the user marked as reviewed (None = never)
    extra: list = field(default_factory=list)    # additional tasks created in the app (local_tasks), visible to the user
    test_words: dict = field(default_factory=dict)  # Sprint 10: active organisation dictionary for FAT/SAT results
    dictionary_version: int | None = None

    @property
    def is_pm(self) -> bool:
        return self.role == PM

    def of(self, kind: str) -> dict:
        return {k: f for (kd, k), f in self.state.items() if kd == kind}

    def own(self, kind: str) -> dict:
        """Records of the user's own departments (the coordinator: all)."""
        return {k: f for k, f in self.of(kind).items() if self.is_pm or f.get('department') in self.scope.departments}

    def href(self, view: str, anchor: str = '') -> str:
        return f'/p/{quote(self.project_id)}/{view}' + (f'#{anchor}' if anchor else '')

    def source_of(self, kind: str, key: str) -> str:
        base = {'Readiness': 'Task', 'HandoffState': 'Handoff'}.get(kind, kind)
        sid = self.origin.get((base, key)) or self.origin.get((kind, key))
        return self.source_names.get(sid, sid or 'źródło projektu')


def build(project_id: str, role: str | None, scope: acl.Scope, today: date, ps: dict, **extra) -> Workspace:
    full = ps.get('state') or {}
    view = acl.filter_state(full, scope)
    names = {ps['primary']['source_id']: 'Harmonogram projektu'}
    names.update({s['source_id']: s.get('name') or s['source_id'] for s in ps.get('sources', [])})
    return Workspace(project_id, role, scope, today, view, ps.get('origin') or {}, names, [ps['primary'], *ps.get('sources', [])], **extra)


def item(tone: str, title: str, sub: str, href: str = '', origin: str = '', rule: str = '') -> dict:
    """One line of a panel. `origin` names the source of a fact; `rule` marks a system inference and how it was made."""
    return {'tone': tone, 'title': title, 'sub': sub, 'href': href, 'origin': origin, 'rule': rule}


# --- shared helpers -------------------------------------------------------------------------------------------------

def _task_line(ws: Workspace, tid: str) -> str:
    t = ws.state.get(('Task', tid), {})
    return f"{tid} · {t.get('title', '')}".strip(' ·')


def _readiness(ws: Workspace, tid: str) -> dict:
    return ws.state.get(('Readiness', tid), {})


def open_tasks(ws: Workspace, own: bool = True) -> list[tuple[str, dict]]:
    tasks = ws.own('Task') if own else ws.of('Task')
    rows = [(tid, t) for tid, t in tasks.items() if t.get('status') != 'DONE']
    return sorted(rows, key=lambda r: (r[1].get('due_date') or '9999', r[0]))


def task_items(ws: Workspace, tids: list[str], why: str = '') -> list[dict]:
    out = []
    for tid in tids:
        t, r = ws.state.get(('Task', tid), {}), _readiness(ws, tid)
        cls = reports.date_class(t.get('due_date'), ws.today)
        tone = 'danger' if cls == 'OVERDUE' or r.get('readiness') == 'BLOCKED' else 'warn' if r.get('readiness') in ('WAITING', 'AT_RISK') else 'info'
        parts = [t.get('department', ''), f"termin {t['due_date']}" if t.get('due_date') else 'bez terminu',
                 {'READY': 'gotowe do rozpoczęcia', 'WAITING': 'czeka', 'AT_RISK': 'zagrożone', 'BLOCKED': 'zablokowane'}.get(r.get('readiness'), '')]
        if r.get('waiting_on'):
            parts.append(f"czeka na: {r['waiting_on']}")
        out.append(item(tone, _task_line(ws, tid), ' · '.join(p for p in [*parts, why] if p), ws.href('project', f'task-{tid}'),
                        ws.source_of('Task', tid)))
    return out


def handoff_case(ws: Workspace, hid: str) -> dict | None:
    return next((c for c in ws.cases if c.get('handoff_id') == hid), None)


def handoffs(ws: Workspace, incoming: bool) -> list[dict]:
    out = []
    for hid, h in sorted(ws.of('HandoffState').items()):
        mine = h.get('to_department' if incoming else 'from_department') in ws.scope.departments
        if h.get('status') not in OPEN_HANDOFF or not (mine or (ws.is_pm and not incoming)):
            continue
        case = handoff_case(ws, hid)
        doc = h.get('doc_id') or h.get('source_task_id', '')
        what = 'potwierdź odbiór' if incoming else f"czeka na potwierdzenie przez: {h.get('to_department', '')}"
        out.append(item('warn', f"{hid} · {doc}" + (f" rew. {h['revision']}" if h.get('revision') else ''),
                        f"{h.get('from_department', '')} → {h.get('to_department', '')} · {what}"
                        + (f" · termin {h['due_date']}" if h.get('due_date') else ''),
                        f"/approvals/{quote(case['case_key'])}" if case else ws.href('documents'), ws.source_of('Handoff', hid)))
    return out


def materials(ws: Workspace) -> list[dict]:
    """Material rows with risks computed on the projection (PF-001): a task link only when the task is visible."""
    tasks, items = ws.of('Task'), ws.of('Material')
    reasons = {m['material_id']: m['reasons'] for m in reports.material_risks(items, tasks, ws.today)}
    return [{'material_id': mid, **m, 'task_title': tasks.get(m.get('task_id') or '', {}).get('title', ''),
             'task_due': tasks.get(m.get('task_id') or '', {}).get('due_date', ''), 'reasons': reasons.get(mid, []),
             'origin': ws.source_of('Material', mid)} for mid, m in sorted(items.items())]


def material_items(ws: Workspace, wanted: tuple[str, ...], statuses: tuple[str, ...] = ()) -> list[dict]:
    out = []
    for m in materials(ws):
        hit = [r for r in m['reasons'] if r in wanted]
        if not hit and m.get('status') not in statuses:
            continue
        impact = f" · wpływ na {m['task_id']} {m['task_title']}".rstrip() if m.get('task_id') else ''
        out.append(item('danger' if 'SHORTAGE' in hit or 'ETA_PASSED' in hit else 'warn', f"{m['material_id']} · {m.get('description', '')}",
                        ', '.join(MATERIAL_REASONS[r] for r in hit) or f"status {label(m.get('status', ''))}"
                        + (f" · ETA {m['eta']}" if m.get('eta') else '') + impact,
                        ws.href('materials', f"mat-{m['material_id']}"), m['origin'],
                        'wniosek systemu: ETA względem terminu zadania' if hit else ''))
    return out


def card_index(ws: Workspace) -> dict[str, dict]:
    """device key -> {'equipment': fields|None, 'signals': [...], 'tests': [...], 'changes': [...], 'shared': bool} from cards."""
    out = {}
    for card in ws.cards:
        entry = {'key': card['key'], 'equipment': None, 'signals': [], 'tests': [], 'changes': [], 'shared': set()}
        for sid, fields in card['records'].items():
            meta = card['meta'][sid]
            if meta['kind'] == 'Equipment':
                entry['equipment'] = fields
            if meta.get('shared'):
                entry['shared'].add(meta['kind'])
        for link in card['links'].values():
            bucket = {'IOPoint': 'signals', 'Commissioning': 'tests', 'Change': 'changes'}.get(link['kind'])
            if bucket:
                for m in link['matches']:
                    entry[bucket].append({**m, 'shared': link['meta'].get(m['key'], {}).get('shared', False)})
        out[card['key']] = entry
    return out


def fat_sat(ws: Workspace, kind: str = '', device: str = '', query: str = '', status: str = '') -> dict:
    """FAT/SAT rows: the scope's own Commissioning records plus tests of devices on its cards (shared fields only)."""
    rows, seen = [], set()
    signals_doc = {}
    for io_key, io in ws.of('IOPoint').items():
        if io.get('device') and io.get('doc_id'):
            signals_doc.setdefault(io['device'], set()).add(io['doc_id'])
    cards = card_index(ws)
    for c in cards.values():
        for s in c['signals']:
            if s.get('doc_id'):
                signals_doc.setdefault(c['key'], set()).add(s['doc_id'])

    def add(key: str, f: dict, shared: bool):
        if key in seen:
            return
        seen.add(key)
        dev = f.get('device', '')
        row = {'test_id': key, 'device': dev, 'test_type': (f.get('test_type') or '').upper(), 'planned_date': f.get('planned_date') or '',
               'result_text': f.get('test_result') or '', 'state': test_state(f.get('test_result'), ws.test_words), 'shared': shared,
               'origin': ws.source_of('Commissioning', key), 'card': dev in cards,
               'documents': sorted(signals_doc.get(dev, ())), 'extra': {}}
        if not shared:
            for name, aliases in TEST_EXTRA.items():
                value = next((f[a] for a in aliases if f.get(a)), '')
                if value:
                    row['extra'][name] = value
        row['overdue'] = row['state'] in ('NOT_RUN', 'NO_DATA') and bool(row['planned_date']) and row['planned_date'] < ws.today.isoformat()
        rows.append(row)
    for key, f in sorted(ws.of('Commissioning').items()):
        add(key, f, False)
    for c in cards.values():
        for t in c['tests']:
            add(t['key'], {**t, 'device': t.get('device') or c['key']}, t['shared'])
    summary = {s: sum(r['state'] == s for r in rows) for s in TEST_STATES}
    summary['total'] = len(rows)
    summary['overdue'] = sum(r['overdue'] for r in rows)
    for t in ('FAT', 'SAT'):
        part = [r for r in rows if r['test_type'] == t]
        summary[t] = {'total': len(part), 'passed': sum(r['state'] == 'PASSED' for r in part)}
    q = query.strip().casefold()
    shown = [r for r in rows if (not kind or r['test_type'] == kind) and (not device or r['device'] == device)
             and (not status or r['state'] == status)
             and (not q or q in ' '.join([r['test_id'], r['device'], r['result_text'], *map(str, r['extra'].values())]).casefold())]
    shown.sort(key=lambda r: (r['state'] == 'PASSED', r['planned_date'] or '9999', r['test_id']))
    return {'rows': shown, 'all': len(rows), 'summary': summary, 'devices': sorted({r['device'] for r in rows if r['device']}),
            'dictionary_version': ws.dictionary_version,
            'available': bool(rows) or any(s.get('type') == 'Commissioning' for s in ws.sources)}


def changes(ws: Workspace, status: str = '', query: str = '') -> dict:
    """Change register: source facts per change + system inferences (impact), clearly separated."""
    cards = card_index(ws)
    by_change: dict[str, dict] = {}
    for key, f in ws.of('Change').items():
        by_change[key] = {**f, 'shared': False}
    for c in cards.values():
        for ch in c['changes']:
            by_change.setdefault(ch['key'], {**ch, 'change_id': ch.get('change_id') or ch['key'], 'shared': True})
    last_event = {}
    for ev in ws.events:
        if ev['entity_kind'] == 'Change':
            last_event.setdefault(ev['entity_key'], ev)
    tests = fat_sat(ws)['rows']
    rows = []
    for cid, f in sorted(by_change.items()):
        tasks = [t.strip() for t in (f.get('affected_task_ids') or '').split(',') if t.strip()]
        visible_tasks = [t for t in tasks if ('Task', t) in ws.state]
        devices = [d.strip() for d in (f.get('device') or '').split(',') if d.strip()]
        depts = sorted({ws.state[('Task', t)].get('department', '') for t in visible_tasks} | ({f['department']} if f.get('department') else set()))
        impact = []
        if f.get('status') == 'PROPOSED':
            impact.append(('info', 'wymaga decyzji (status PROPOSED w rejestrze)'))
        for t in visible_tasks:
            task, r = ws.state[('Task', t)], _readiness(ws, t)
            if task.get('status') != 'DONE' and reports.date_class(task.get('due_date'), ws.today) == 'OVERDUE':
                impact.append(('danger', f'{t}: zadanie po terminie'))
            elif r.get('readiness') in ('BLOCKED', 'AT_RISK'):
                impact.append(('warn', f"{t}: {'zablokowane' if r['readiness'] == 'BLOCKED' else 'zagrożone'}"))
        open_tests = [x['test_id'] for x in tests if x['device'] in devices and x['state'] != 'PASSED']
        if open_tests and f.get('status') not in CLOSED_CHANGE:
            impact.append(('warn', f"otwarte testy FAT/SAT urządzenia: {', '.join(open_tests)}"))
        ev = last_event.get(cid)
        rows.append({'change_id': cid, 'title': f.get('title', ''), 'status': f.get('status', ''), 'devices': devices,
                     'tasks': visible_tasks, 'departments': depts, 'shared': f['shared'], 'origin': ws.source_of('Change', cid),
                     'registered_at': ev['at_local'] if ev else '', 'new': bool(ev and ws.seen_event is not None and ev['id'] > ws.seen_event),
                     'impact': impact, 'cards': [d for d in devices if d in cards]})
    q = query.strip().casefold()
    shown = [r for r in rows if (not status or r['status'] == status) and
             (not q or q in ' '.join([r['change_id'], r['title'], *r['devices'], *r['tasks']]).casefold())]
    shown.sort(key=lambda r: (r['status'] in CLOSED_CHANGE, not r['new'], r['change_id']))
    return {'rows': shown, 'all': len(rows), 'statuses': sorted({r['status'] for r in rows if r['status']}),
            'available': bool(rows) or any(s.get('type') == 'Changes' for s in ws.sources)}


def new_events(ws: Workspace) -> list[dict]:
    if ws.seen_event is None:
        return ws.events[:10]
    return [e for e in ws.events if e['id'] > ws.seen_event]


def freshness_items(ws: Workspace) -> list[dict]:
    out = []
    for s in ws.sources:
        name = ws.source_names.get(s['source_id'], s['source_id'])
        if s.get('status') != 'AVAILABLE':
            out.append(item('danger', name, f"{reports_status(s.get('status'))} · ostatnia poprawna walidacja {s.get('last_valid_as_of') or 'brak'}",
                            ws.href('data-sources'), name))
        elif s.get('business_state') == 'OLD':
            out.append(item('warn', name, f"dane właściciela sprzed {s.get('business_age_days')} dni — potwierdź aktualność u właściciela",
                            ws.href('data-sources'), name, 'wniosek systemu: próg aktualności biznesowej projektu'))
    return out


def reports_status(status) -> str:
    return {'UNAVAILABLE': 'źródło niedostępne', 'STALE': 'dane nieaktualne', 'NOT_INGESTED': 'nie wczytano'}.get(status or '', str(status or ''))


# --- panels ---------------------------------------------------------------------------------------------------------

def _p(pid: str, title: str, icon: str, items: list[dict], empty: str, more: str = '', more_label: str = 'Pokaż wszystko') -> dict:
    return {'id': pid, 'title': title, 'icon': icon, 'items': items, 'empty': empty, 'more': more, 'more_label': more_label}


def panel_my_tasks(ws, title='Moje zadania'):
    return _p('my_tasks', title, 'check', task_items(ws, [t for t, _ in open_tasks(ws)][:8]), 'Brak otwartych zadań Twojego działu.',
              ws.href('my-tasks'))


def panel_attention(ws):
    s = ws.report.get('sections', {})
    items = task_items(ws, [t['task_id'] for t in s.get('overdue', [])] + [t['task_id'] for t in s.get('blocked', [])
                                                                          if t['task_id'] not in {o['task_id'] for o in s.get('overdue', [])}])
    items += handoffs(ws, incoming=False)
    items += material_items(ws, ('SHORTAGE', 'ETA_PASSED'))
    return _p('attention', 'Wymaga reakcji', 'alert', items[:10], 'Brak opóźnień, blokad i braków materiałowych.', ws.href('project'),
              'Harmonogram projektu')


def panel_decisions(ws):
    s = ws.report.get('sections', {})
    items = [item('info', f"{c['case_key']} · {c['title']}", f"{c['type_label']} · decyzja w aplikacji", f"/approvals/{quote(c['case_key'])}",
                  'Zatwierdzenia') for c in ws.cases if not c.get('handoff_id')]
    items += [item('info', f"{d['id']} · {d.get('title') or ''}".strip(' ·'), 'Zmiana projektowa ze statusem PROPOSED',
                   ws.href('changes', f"chg-{d['id']}"), ws.source_of('Change', d['id'])) for d in s.get('decisions_required', [])]
    return _p('decisions', 'Decyzje do podjęcia', 'check', items, 'Brak oczekujących decyzji.', '/approvals', 'Zatwierdzenia')


def panel_cross_blockers(ws):
    """Tasks waiting on another department's unfinished predecessor — and who can unblock them (that department)."""
    items = []
    for d in ws.of('Dependency').values():
        tid, pre = d.get('task_id'), d.get('depends_on_task_id')
        t, p = ws.state.get(('Task', tid)), ws.state.get(('Task', pre))
        if not t or not p or t.get('status') == 'DONE' or p.get('status') == 'DONE' or t.get('department') == p.get('department'):
            continue
        if _readiness(ws, tid).get('readiness') not in ('WAITING', 'BLOCKED', 'AT_RISK'):
            continue
        items.append(item('warn', f"{tid} ({t.get('department')}) czeka na {pre} ({p.get('department')})",
                          f"Może rozwiązać: {p.get('department')} · {p.get('owner') or 'właściciel zadania'}"
                          + (f" · termin poprzednika {p['due_date']}" if p.get('due_date') else ''),
                          ws.href('project', f'task-{pre}'), ws.source_of('Task', pre), 'wniosek systemu: zależność między zadaniami'))
    return _p('cross_blockers', 'Blokady między działami', 'flow', items[:5], 'Żaden dział nie czeka na inny.', ws.href('flow'),
              'Przepływ informacji')


def panel_freshness(ws):
    return _p('freshness', 'Aktualność danych', 'database', freshness_items(ws), 'Wszystkie źródła aktualne.', ws.href('data-sources'), 'Źródła danych')


def panel_mail(ws):
    items = [item('warn', m.get('subject') or m['message_key'], f"{m.get('sender', '')} · {'szkic do przygotowania' if not m.get('case_key') else 'szkic do poprawy'}",
                  f"/mail-center/{quote(m['message_key'])}", 'Centrum korespondencji') for m in ws.mail]
    return _p('mail', 'Korespondencja wymagająca reakcji', 'mail', items[:6], 'Brak wiadomości czekających na reakcję.', '/mail-center',
              'Korespondencja')


def panel_since(ws):
    evs = new_events(ws)
    title = 'Nowe od ostatniego przeglądu' if ws.seen_event is not None else 'Ostatnie zmiany'
    items = [item('info', label(ev['event_type']), f"{ev['entity_key']}" + (f" · {change_text(ev['event_type'], ev['old'], ev['new'])}" if ev['old'] or ev['new'] else '')
                  + f" · {ev['at_local']}", ws.href('history'), 'historia zdarzeń') for ev in evs[:6]]
    panel = _p('since', title, 'clock', items, 'Nic nowego od ostatniego przeglądu.', ws.href('history'), 'Historia zmian')
    panel['mark_seen'] = bool(evs)
    return panel


def panel_incoming(ws, title='Przekazania do potwierdzenia'):
    return _p('incoming', title, 'handoff', handoffs(ws, incoming=True), 'Brak przekazań czekających na Twoje potwierdzenie.', ws.href('documents'),
              'Dokumentacja')


def panel_outgoing(ws):
    return _p('outgoing', 'Oczekujące przekazania', 'handoff', handoffs(ws, incoming=False), 'Wszystkie Twoje przekazania potwierdzone.',
              ws.href('flow'), 'Przepływ informacji')


def _doc_item(ws, did, d, why=''):
    tone = 'ok' if d.get('status') == 'APPROVED' else 'warn'
    return item(tone, f"{did} · {d.get('title', '')}", f"rew. {d.get('revision') or '—'} · {label(d.get('status')) or 'brak statusu'}"
                + (f' · {why}' if why else ''), ws.href('documents', f'doc-{did}'), ws.source_of('Document', did))


def panel_pending_docs(ws, title='Oczekująca dokumentacja elektryczna'):
    """Documents the scope waits for: received (handoff) or referenced by its own I/O signals, not yet approved."""
    items, seen = [], set()
    docs = ws.of('Document')
    for io in ws.own('IOPoint').values():
        did = io.get('doc_id')
        if not did or did in seen:
            continue
        seen.add(did)
        if did in docs:
            if docs[did].get('status') != 'APPROVED':
                items.append(_doc_item(ws, did, docs[did], f"sygnały: {io.get('io_tag', '')}"))
        else:
            items.append(item('info', did, 'dokument wskazany w Twojej liście I/O — status u właściciela dokumentu (poza Twoim zakresem)',
                              ws.href('cards'), ws.source_of('IOPoint', io.get('io_tag', ''))))
    for did, d in docs.items():
        if did not in seen and d.get('department') not in ws.scope.departments and d.get('status') != 'APPROVED':
            items.append(_doc_item(ws, did, d, 'przekazany do Twojego działu'))
    return _p('pending_docs', title, 'file', items[:8], 'Brak oczekującej dokumentacji.', ws.href('documents'), 'Dokumentacja')


def panel_own_docs(ws, title='Dokumentacja i rewizje'):
    docs = sorted(ws.own('Document').items(), key=lambda kv: (kv[1].get('status') == 'APPROVED', kv[0]))
    return _p('own_docs', title, 'file', [_doc_item(ws, k, d) for k, d in docs][:8], 'Brak dokumentów Twojego działu w rejestrze.',
              ws.href('documents'), 'Dokumentacja')


def panel_current_docs(ws):
    docs = sorted(ws.of('Document').items())
    items = [_doc_item(ws, k, d, 'aktualna rewizja') for k, d in docs if d.get('status') == 'APPROVED']
    return _p('current_docs', 'Aktualna dokumentacja', 'file', items[:8], 'Brak zatwierdzonej dokumentacji w Twoim zakresie.',
              ws.href('documents'), 'Dokumentacja')


def panel_record_events(ws, kind: str, title: str, icon: str, view: str):
    items = [item('info', f"{ev['entity_key']} · {label(ev['event_type'])}", (f"{ev['field']}: " if ev.get('field') else '')
                  + f"{label(ev['old']) or '—'} → {label(ev['new']) or '—'} · {ev['at_local']}", ws.href(view), ws.source_of(kind, ev['entity_key']))
             for ev in ws.events if ev['entity_kind'] == kind][:8]
    return _p(f'events_{kind}', title, icon, items, 'Brak zmian w ostatnim okresie.', ws.href(view))


def panel_missing_devices(ws):
    """Devices named by the scope's own I/O signals without a record in the device list (relation configured)."""
    cards = card_index(ws)
    if not ws.cards:
        return _p('missing_devices', 'Brakujące urządzenia', 'package', [], 'Relacja „urządzenie → sygnały I/O” nie jest skonfigurowana — brak danych do porównania.')
    items = []
    for io_key, io in sorted(ws.own('IOPoint').items()):
        dev = io.get('device')
        if dev and (dev not in cards or cards[dev]['equipment'] is None):
            items.append(item('warn', f"{dev}", f"sygnał {io_key} wskazuje urządzenie spoza listy urządzeń", ws.href('cards'),
                              ws.source_of('IOPoint', io_key), 'wniosek systemu: brak rekordu w relacji urządzenie → sygnały'))
    return _p('missing_devices', 'Brakujące urządzenia', 'package', items[:8], 'Każdy sygnał wskazuje urządzenie z listy urządzeń.', ws.href('cards'))


def panel_start_readiness(ws, title='Gotowość do rozpoczęcia programowania'):
    items = []
    for tid, t in open_tasks(ws):
        r = _readiness(ws, tid).get('readiness', 'UNKNOWN')
        label = {'READY': 'można rozpocząć', 'WAITING': 'czeka na poprzedników', 'AT_RISK': 'zagrożone', 'BLOCKED': 'zablokowane'}.get(r, 'brak danych o gotowości')
        tone = {'READY': 'ok', 'WAITING': 'warn', 'AT_RISK': 'warn', 'BLOCKED': 'danger'}.get(r, 'info')
        waiting = _readiness(ws, tid).get('waiting_on')
        items.append(item(tone, _task_line(ws, tid), label + (f' · {waiting}' if waiting else ''), ws.href('project', f'task-{tid}'),
                          ws.source_of('Task', tid), 'wniosek systemu: gotowość z zależności, przekazań i materiałów'))
    return _p('start_readiness', title, 'check', items[:6], 'Brak otwartych zadań.', ws.href('my-tasks'))


def panel_changes(ws, title='Zmiany wymagające reakcji'):
    rows = [r for r in changes(ws)['rows'] if r['status'] not in CLOSED_CHANGE]
    items = [item('warn' if r['status'] == 'PROPOSED' else 'info', f"{r['change_id']} · {r['title']}",
                  f"{label(r['status']) or 'brak statusu'}" + (f" · urządzenia: {', '.join(r['devices'])}" if r['devices'] else '')
                  + (f" · zadania: {', '.join(r['tasks'])}" if r['tasks'] else ''), ws.href('changes', f"chg-{r['change_id']}"), r['origin'])
             for r in rows]
    return _p('changes', title, 'flow', items[:8], 'Brak otwartych zmian w Twoim zakresie.', ws.href('changes'), 'Rejestr zmian')


def panel_tests(ws, title='Testy FAT/SAT'):
    data = fat_sat(ws)
    open_rows = [r for r in data['rows'] if r['state'] != 'PASSED']
    items = [item('danger' if r['state'] in ('FAILED', 'BLOCKED') or r['overdue'] else 'info', f"{r['test_id']} · {r['test_type'] or 'test'} · {r['device']}",
                  TEST_STATES[r['state']] + (f" („{r['result_text']}”)" if r['result_text'] and r['state'] == 'UNRECOGNISED' else '')
                  + (f" · plan {r['planned_date']}" if r['planned_date'] else '') + (' · po planowanym terminie' if r['overdue'] else ''),
                  ws.href('tests', f"test-{r['test_id']}"), r['origin']) for r in open_rows]
    s = data['summary']
    panel = _p('tests', title, 'shield', items[:8], 'Wszystkie testy w Twoim zakresie zaliczone.' if s['total'] else 'Brak testów FAT/SAT w Twoim zakresie.',
               ws.href('tests'), 'Widok FAT/SAT')
    panel['summary'] = f"{s['PASSED']}/{s['total']} zaliczonych" if s['total'] else ''
    return panel


def panel_instruments(ws):
    cards = card_index(ws)
    items = []
    for key, f in sorted(ws.own('Equipment').items()):
        sig = len(cards.get(f.get('tag') or key, {}).get('signals', []))
        items.append(item('info' if sig else 'warn', f"{key} · {f.get('name') or f.get('description') or ''}".strip(' ·'),
                          (f"szafa {f['cabinet']} · " if f.get('cabinet') else '') + (f'{sig} sygnał(y) I/O' if sig else 'brak powiązanych sygnałów I/O'),
                          ws.href('cards'), ws.source_of('Equipment', key), '' if sig else 'wniosek systemu: relacja urządzenie → sygnały'))
    return _p('instruments', 'Aparatura i urządzenia', 'package', items[:10], 'Brak urządzeń Twojego działu w liście urządzeń.', ws.href('cards'),
              'Urządzenia i I/O')


def panel_missing_data(ws):
    """Own device records with empty fields that other records of the same list fill (data gaps, no guessing)."""
    own = ws.own('Equipment')
    used = {k for f in own.values() for k, v in f.items() if v and k != 'department'}
    items = []
    for key, f in sorted(own.items()):
        gaps = sorted(k for k in used if not f.get(k))
        if gaps:
            items.append(item('warn', key, 'brak: ' + ', '.join(gaps), ws.href('cards'), ws.source_of('Equipment', key),
                              'wniosek systemu: pole wypełnione w innych rekordach listy'))
    return _p('missing_data', 'Braki danych technicznych', 'alert', items[:8], 'Brak pustych pól w Twoich rekordach.', ws.href('cards'))


def panel_dependents(ws):
    own = set(ws.own('Task'))
    items = []
    for d in ws.of('Dependency').values():
        if d.get('depends_on_task_id') in own and d.get('task_id') not in own and ('Task', d.get('task_id')) in ws.state:
            items += task_items(ws, [d['task_id']], f"zależy od {d['depends_on_task_id']}")
    return _p('dependents', 'Zadania zależne od Twojej pracy', 'flow', items[:8], 'Inne działy nie czekają na Twoje zadania.', ws.href('flow'))


def panel_missing_info(ws):
    items = [i for i in task_items(ws, [t for t, _ in open_tasks(ws)]) if i['tone'] in ('warn', 'danger')]
    return _p('missing_info', 'Brakujące informacje i blokady', 'alert', items[:8], 'Twoje zadania nie czekają na informacje.', ws.href('my-tasks'))


def panel_ready(ws):
    tids = [t for t, _ in open_tasks(ws) if _readiness(ws, t).get('readiness') == 'READY']
    return _p('ready', 'Zadania gotowe do realizacji', 'check', task_items(ws, tids)[:8], 'Brak zadań gotowych do rozpoczęcia.', ws.href('my-tasks'))


def panel_blocked(ws):
    tids = [t for t, _ in open_tasks(ws) if _readiness(ws, t).get('readiness') in ('BLOCKED', 'WAITING', 'AT_RISK')]
    return _p('blocked', 'Zadania zablokowane lub zagrożone', 'alert', task_items(ws, tids)[:8], 'Brak zablokowanych zadań.', ws.href('my-tasks'))


def panel_material_availability(ws):
    own = set(ws.own('Task'))
    items = []
    for m in materials(ws):
        if m.get('task_id') in own:
            risk = ', '.join(MATERIAL_REASONS[r] for r in m['reasons'])
            items.append(item('danger' if m['reasons'] else 'ok', f"{m['material_id']} · {m.get('description', '')}",
                              f"{label(m.get('status')) or 'brak statusu'}" + (f" · ETA {m['eta']}" if m.get('eta') else '') + f" · do {m['task_id']}"
                              + (f' · {risk}' if risk else ''), ws.href('materials', f"mat-{m['material_id']}"), m['origin'],
                              'wniosek systemu: ETA względem terminu zadania' if risk else ''))
    return _p('material_availability', 'Dostępność materiałów', 'package', items[:8], 'Brak materiałów powiązanych z Twoimi zadaniami.',
              ws.href('materials'), 'Materiały')


def panel_device_readiness(ws):
    cards = card_index(ws)
    tests = fat_sat(ws)['rows']
    items = []
    for key, c in sorted(cards.items()):
        gaps = []
        if c['equipment'] is None:
            gaps.append('brak w liście urządzeń')
        if not c['signals']:
            gaps.append('brak sygnałów I/O')
        dev_tests = [t for t in tests if t['device'] == key]
        failed = [t['test_id'] for t in dev_tests if t['state'] in ('FAILED', 'BLOCKED')]
        open_changes = [ch['key'] for ch in c['changes'] if ch.get('status') not in CLOSED_CHANGE]
        if failed:
            gaps.append('testy niezaliczone/zablokowane: ' + ', '.join(failed))
        if open_changes:
            gaps.append('otwarte zmiany: ' + ', '.join(open_changes))
        passed = sum(t['state'] == 'PASSED' for t in dev_tests)
        items.append(item('warn' if gaps else 'ok', key, ('; '.join(gaps) if gaps else 'dane kompletne') + (f' · testy {passed}/{len(dev_tests)}' if dev_tests else ''),
                          ws.href('cards'), 'karty urządzeń', 'wniosek systemu: kompletność karty urządzenia'))
    items.sort(key=lambda i: i['tone'] == 'ok')
    return _p('device_readiness', 'Gotowość urządzeń', 'package', items[:10], 'Brak kart urządzeń w Twoim zakresie.', ws.href('cards'),
              'Urządzenia i I/O')


def panel_nonconformities(ws):
    rows = [r for r in fat_sat(ws)['rows'] if r['state'] in ('FAILED', 'BLOCKED') or r['extra'].get('nonconformity')]
    items = [item('danger', f"{r['test_id']} · {r['device']}", TEST_STATES[r['state']] + (f" · {r['extra']['nonconformity']}" if r['extra'].get('nonconformity') else ''),
                  ws.href('tests', f"test-{r['test_id']}"), r['origin']) for r in rows]
    return _p('nonconformities', 'Otwarte niezgodności ze źródeł', 'alert', items[:8], 'Źródła nie wykazują niezgodności.', ws.href('tests'), 'Widok FAT/SAT')


def panel_needed_docs(ws):
    tests = fat_sat(ws)['rows']
    docs = ws.of('Document')
    items, seen = [], set()
    for t in tests:
        for did in t['documents']:
            if did in seen:
                continue
            seen.add(did)
            if did in docs:
                items.append(_doc_item(ws, did, docs[did], f"potrzebny do testu {t['test_id']}"))
            else:
                items.append(item('info', did, f"wskazany w sygnałach urządzenia {t['device']} — status u właściciela dokumentu", ws.href('cards'), 'lista I/O'))
    return _p('needed_docs', 'Dokumentacja potrzebna do uruchomienia', 'file', items[:8], 'Brak powiązań testów z dokumentacją.', ws.href('documents'))


def panel_extra(ws):
    """Additional tasks created in the app — never source records: key LT-n and an explicit marker."""
    rows = sorted(ws.extra, key=lambda t: (t['priority'] != 'HIGH', t['due_date'] or '9999'))
    items = [item('danger' if t['due_date'] and t['due_date'] < ws.today.isoformat() else 'warn' if t['priority'] == 'HIGH' else 'info',
                  f"{t['task_key']} · {t['title']}",
                  f"zadanie w aplikacji · {t['assignee']} ({t['department']}) · " + (f"termin {t['due_date']}" if t['due_date'] else 'bez terminu')
                  + f" · {label(t['status'])}" + (' · priorytet wysoki' if t['priority'] == 'HIGH' else ''),
                  ws.href(f"extra-tasks/{t['task_key']}"), 'aplikacja ProjectFlow (nie plik źródłowy)') for t in rows]
    return _p('extra', 'Zadania dodatkowe', 'check', items[:8], 'Brak otwartych zadań dodatkowych.', ws.href('extra-tasks'), 'Wszystkie zadania dodatkowe')


def panel_purchase(ws, pid, title, wanted, statuses=(), empty='Brak pozycji w Twoim zakresie.'):
    return _p(pid, title, 'package', material_items(ws, wanted, statuses)[:8], empty, ws.href('materials'), 'Materiały')


ROLE_PANELS = {
    'PROJECT_MANAGER': ('attention', 'decisions', 'cross_blockers', 'materials_risk', 'extra', 'freshness', 'mail', 'since'),
    'AUTOMATION_ENGINEERING': ('my_tasks', 'extra', 'incoming', 'pending_docs', 'io_changes', 'missing_devices', 'start_readiness', 'changes', 'tests'),
    'ELECTRICAL_ENGINEERING': ('my_tasks', 'extra', 'own_docs', 'outgoing', 'incoming', 'missing_info', 'device_changes', 'dependents'),
    'INSTRUMENTATION_ENGINEERING': ('my_tasks', 'extra', 'instruments', 'missing_data', 'own_docs', 'changes', 'incoming'),
    'PURCHASING': ('to_order', 'late', 'shortages', 'at_risk', 'my_tasks', 'extra'),
    'ASSEMBLY': ('ready', 'blocked', 'extra', 'missing_documents', 'current_docs', 'material_availability', 'changes_info'),
    'COMMISSIONING': ('device_readiness', 'my_tasks_co', 'extra', 'tests', 'nonconformities', 'changes', 'needed_docs'),
}
DEFAULT_PANELS = ('my_tasks', 'extra', 'incoming', 'blocked', 'changes', 'since')

BUILDERS = {
    'attention': panel_attention, 'decisions': panel_decisions, 'cross_blockers': panel_cross_blockers,
    'materials_risk': lambda ws: panel_purchase(ws, 'materials_risk', 'Braki materiałowe', ('SHORTAGE', 'ETA_PASSED', 'ETA_AFTER_TASK_DUE'),
                                                 empty='Brak braków i dostaw zagrażających terminom.'),
    'extra': panel_extra, 'freshness': panel_freshness, 'mail': panel_mail, 'since': panel_since, 'my_tasks': panel_my_tasks,
    'my_tasks_co': lambda ws: panel_my_tasks(ws, 'Zadania uruchomieniowe'),
    'incoming': panel_incoming, 'outgoing': panel_outgoing, 'pending_docs': panel_pending_docs, 'own_docs': panel_own_docs,
    'current_docs': panel_current_docs, 'missing_documents': lambda ws: panel_incoming(ws, 'Brakujące lub niepotwierdzone dokumenty'),
    'io_changes': lambda ws: panel_record_events(ws, 'IOPoint', 'Zmiany w liście I/O', 'flow', 'cards'),
    'device_changes': lambda ws: panel_changes(ws, 'Zmiany urządzeń'), 'missing_devices': panel_missing_devices,
    'start_readiness': panel_start_readiness, 'changes': panel_changes,
    'changes_info': lambda ws: panel_changes(ws, 'Informacje o zmianach'), 'tests': panel_tests, 'instruments': panel_instruments,
    'missing_data': panel_missing_data, 'dependents': panel_dependents, 'missing_info': panel_missing_info,
    'to_order': lambda ws: panel_purchase(ws, 'to_order', 'Materiały do zamówienia', (), ('REQUESTED', 'SHORTAGE'), empty='Brak materiałów do zamówienia.'),
    'late': lambda ws: panel_purchase(ws, 'late', 'Opóźnione dostawy', ('ETA_PASSED',), empty='Brak dostaw po terminie.'),
    'shortages': lambda ws: panel_purchase(ws, 'shortages', 'Braki materiałowe', ('SHORTAGE',), empty='Brak braków materiałowych.'),
    'at_risk': lambda ws: panel_purchase(ws, 'at_risk', 'Dostawy zagrożone — wpływ na zadania', ('ETA_AFTER_TASK_DUE', 'ETA_UNKNOWN'),
                                    empty='Żadna dostawa nie zagraża terminom zadań.'),
    'ready': panel_ready, 'blocked': panel_blocked, 'material_availability': panel_material_availability,
    'device_readiness': panel_device_readiness, 'nonconformities': panel_nonconformities, 'needed_docs': panel_needed_docs,
}


def panels(ws: Workspace) -> list[dict]:
    return [BUILDERS[p](ws) for p in ROLE_PANELS.get(ws.role or '', DEFAULT_PANELS)]


def pending_cases(conn_ctl, user: dict, project_id: str) -> list[dict]:
    """Approval cases the user can decide in this project, with the handoff they confirm (DOCUMENT_HANDOFF)."""
    from . import approvals
    out = []
    for c in approvals.listing(conn_ctl, user, 'mine'):
        if c['project_id'] != project_id:
            continue
        proposal = json.loads(conn_ctl.execute('SELECT proposal_json FROM approval_versions WHERE case_id = ? AND version = ?',
                                               (c['id'], c['version'])).fetchone()[0])
        op = proposal.get('operation') or {}
        out.append({'case_key': c['case_key'], 'title': c['title'], 'case_type': c['case_type'],
                    'type_label': approvals.CASE_TYPES.get(c['case_type'], c['case_type']),
                    'handoff_id': (op.get('handoff') or {}).get('handoff_id') if op.get('type') == 'HANDOFF_CONFIRM' else None})
    return out


# --- information center (Sprint 09 / ETAP I): a projection of the EXISTING queues, not a second notification system ----

CATEGORIES = {'ACTION': 'Wymagane działanie', 'APPROVAL': 'Zatwierdzenie', 'DEADLINE': 'Zagrożenie terminowe', 'WARNING': 'Ostrzeżenie',
              'INFO': 'Informacja'}
CATEGORY_TONE = {'ACTION': 'warn', 'APPROVAL': 'info', 'DEADLINE': 'danger', 'WARNING': 'warn', 'INFO': 'neutral'}
TECHNICAL_EVENTS = frozenset({'BASELINE_CREATED', 'SOURCE_RECOVERED', 'SOURCE_READ_SUPERSEDED', 'ROUTING_NO_RULE',
                              'ROUTING_UNMAPPED_DEPARTMENT', 'ROUTING_NO_RECIPIENT'})
EVENT_CATEGORY = {'HANDOFF_READY': 'ACTION', 'HANDOFF_REACCEPTANCE_REQUIRED': 'ACTION', 'HANDOFF_REJECTED': 'ACTION',
                  'MATERIAL_SHORTAGE': 'ACTION', 'TASK_DUE_DATE_CHANGED': 'DEADLINE', 'MATERIAL_ETA_CHANGED': 'DEADLINE',
                  'SOURCE_UNAVAILABLE': 'WARNING', 'FINDING_RAISED': 'WARNING', 'CHANGE_PROPOSED': 'INFO'}
REMINDER_CATEGORY = {'TASK_DUE_SOON': 'DEADLINE', 'TASK_OVERDUE': 'DEADLINE', 'TASK_ESCALATION': 'DEADLINE', 'HANDOFF_WAITING': 'ACTION',
                     'HANDOFF_ESCALATION': 'ACTION', 'APPROVAL_PENDING': 'APPROVAL', 'APPROVAL_ESCALATION': 'APPROVAL'}
NEXT_STEP = {'HANDOFF_READY': 'potwierdź odbiór lub odrzuć z przyczyną', 'HANDOFF_REACCEPTANCE_REQUIRED': 'potwierdź nową rewizję',
             'HANDOFF_REJECTED': 'popraw rezultat i przekaż ponownie', 'MATERIAL_SHORTAGE': 'uzgodnij dostawę lub zamiennik',
             'TASK_DUE_DATE_CHANGED': 'sprawdź wpływ nowego terminu', 'MATERIAL_ETA_CHANGED': 'sprawdź wpływ dostawy na zadanie',
             'SOURCE_UNAVAILABLE': 'poproś właściciela pliku o udostępnienie', 'TASK_READINESS_CHANGED': 'sprawdź, na co czeka zadanie'}


def _event_category(event_type: str, new: str) -> str:
    if event_type == 'TASK_READINESS_CHANGED':
        return 'DEADLINE' if new in ('AT_RISK', 'BLOCKED') else 'INFO'
    return EVENT_CATEGORY.get(event_type, 'INFO')


def _context_of(ws: Workspace, kind: str, key: str) -> dict:
    """Deadline and who can resolve it, from the record in the user's projection (nothing if it is not visible)."""
    base = {'HandoffState': 'HandoffState', 'Handoff': 'HandoffState', 'Readiness': 'Task'}.get(kind, kind)
    f = ws.state.get((base, key)) or ws.state.get((kind, key)) or {}
    if base == 'Task':
        return {'deadline': f.get('due_date') or '', 'who': ' · '.join(x for x in (f.get('department'), f.get('owner')) if x),
                'href': ws.href('project', f'task-{key}')}
    if base == 'HandoffState':
        case = handoff_case(ws, key)
        return {'deadline': f.get('due_date') or '', 'who': f.get('to_department', ''),
                'href': f"/approvals/{quote(case['case_key'])}" if case else ws.href('documents')}
    if base == 'Material':
        return {'deadline': f.get('eta') or '', 'who': f.get('department', ''), 'href': ws.href('materials', f'mat-{key}')}
    if base == 'Change':
        return {'deadline': '', 'who': f.get('department', ''), 'href': ws.href('changes', f'chg-{key}')}
    if base == 'Document':
        return {'deadline': '', 'who': f.get('department', ''), 'href': ws.href('documents', f'doc-{key}')}
    return {'deadline': '', 'who': '', 'href': ws.href('history')}


def info_center(ws: Workspace, queue: list[dict], reminders: list[dict], technical: bool = False) -> list[dict]:
    """Grouped items answering: what changed, why it concerns me, do I have to act, by when, who resolves it, where from.
    `queue` = data.notifications (routed to the user's role; everything for the coordinator), `reminders` = the role's
    reminders; approval cases come from ws.cases. Technical events are left out unless `technical`."""
    groups: dict[tuple, dict] = {}

    def add(category, kind, key, what, why, step, at, origin, deadline='', who='', href=''):
        g = groups.setdefault((category, kind, key), {'category': category, 'label': CATEGORIES[category], 'tone': CATEGORY_TONE[category],
                                                       'subject': f'{label(kind)} {key}'.strip(), 'what': [], 'why': why, 'step': step,
                                                       'deadline': deadline, 'who': who, 'href': href, 'origin': origin, 'at': at, 'count': 0})
        g['count'] += 1
        if what not in g['what']:
            g['what'].append(what)
        g['at'] = max(g['at'], at)
        g['step'] = g['step'] or step
    role = label(ws.role or '')
    for n in queue:
        etype = n['event_type']
        if etype in TECHNICAL_EVENTS and not technical:
            continue
        kind, _, key = n['entity'].partition(' ')
        ctx = _context_of(ws, kind, key)
        category = _event_category(etype, n.get('new', ''))
        what = label(etype) + (f": {label(n['old']) or '—'} → {label(n['new']) or '—'}" if n.get('old') or n.get('new') else '')
        why = 'koordynujesz projekt' if ws.is_pm else f'reguła przepływu informacji kieruje to do roli {role}'
        add(category, kind, key, what, why, NEXT_STEP.get(etype, '') if category in ('ACTION', 'DEADLINE', 'WARNING') else '',
            n['at_local'], ws.source_of(kind, key) if kind else 'źródło projektu', ctx['deadline'], ctx['who'], ctx['href'])
    for r in reminders:
        category = REMINDER_CATEGORY.get(r['kind'], 'INFO')
        ctx = _context_of(ws, r['entity_kind'], r['entity_key'])
        add(category, r['entity_kind'], r['entity_key'], {'TASK_DUE_SOON': 'zbliża się termin', 'TASK_OVERDUE': 'termin minął',
                                                          'TASK_ESCALATION': 'eskalacja: termin minął', 'HANDOFF_WAITING': 'przekazanie czeka',
                                                          'HANDOFF_ESCALATION': 'eskalacja: przekazanie czeka',
                                                          'APPROVAL_PENDING': 'sprawa czeka na decyzję',
                                                          'APPROVAL_ESCALATION': 'eskalacja: sprawa bez decyzji'}.get(r['kind'], r['kind']),
            f'przypomnienie dla roli {role}', 'zajmij się sprawą lub wycisz przypomnienie z uzasadnieniem', r.get('at_local', r['created_at']),
            'przypomnienia (aplikacja)', ctx['deadline'], ctx['who'], ctx['href'])
    for c in ws.cases:
        add('APPROVAL', 'Sprawa', c['case_key'], c['title'], f"jesteś w roli zatwierdzającej ({c['type_label']})",
            'zdecyduj: zatwierdź, odrzuć lub poproś o zmiany', '', 'Zatwierdzenia (aplikacja)', '', 'Ty', f"/approvals/{quote(c['case_key'])}")
    for s in freshness_items(ws):
        add('WARNING', 'Źródło', s['title'], s['sub'], 'dane tego źródła zasilają Twoje widoki', 'potwierdź aktualność u właściciela danych',
            '', s['origin'], '', 'właściciel źródła', s['href'])
    order = {'APPROVAL': 0, 'ACTION': 1, 'DEADLINE': 2, 'WARNING': 3, 'INFO': 4}
    return sorted(groups.values(), key=lambda g: (order[g['category']], g['deadline'] or '9999', g['subject']))
