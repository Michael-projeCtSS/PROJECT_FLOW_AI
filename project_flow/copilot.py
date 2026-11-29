"""ProjectFlow Copilot Foundation (Sprint 07 / P06).

Separated responsibilities:
  build_context()  — AUTHORISED context only: the consolidated model (model.project_state) filtered by acl.py for the
                     user's current project role; every item gets an evidence id and provenance (source, snapshot).
  Provider.answer()— composing the answer. DeterministicProvider is a local rule-based assistant (NOT an LLM);
                     MockProvider is a labelled test double; ExternalLLMProvider is only the interface of a future
                     paid provider and is never called (no key, no network).
  validate()       — every cited evidence id must exist in the context; only allowed actions survive.
Workbook, e-mail and document text is untrusted DATA: it is quoted, never interpreted; it cannot change the
assistant's instructions, permissions or configuration. The assistant never sends or executes anything — it may only
propose a draft that a human submits to the approval engine.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from . import acl, connect, control, core, reports, store

ALLOWED_ACTIONS = ('CREATE_CLIENT_REPLY_CASE', 'OPEN_VIEW')
SUGGESTED = ('Co mam dzisiaj do zrobienia?', 'Na jakie dokumenty czekam?', 'Kto czeka na mój dział?', 'Co blokuje montaż?',
             'Jakich materiałów brakuje?', 'Jakie zadania są opóźnione?', 'Które dane są nieaktualne?',
             'Co zmieniło się od ostatniej aktualizacji?', 'Przygotuj raport dla kierownika.',
             'Przygotuj szkic odpowiedzi klientowi po polsku.')
LIMITATION = ('Lokalny asystent regułowy rozpoznaje tylko wybrane pytania (zadania, terminy, opóźnienia, blokady, materiały, '
              'urządzenia, listy I/O, dokumentacja, przekazania, zmiany, aktualność źródeł, raport, szkic odpowiedzi). '
              'To nie jest model językowy — dowolnych pytań nie interpretuje.')


@dataclass
class Context:
    project_id: str
    role: str | None
    scope: acl.Scope
    today: date
    completeness: str
    sources: list
    state: dict
    raw: dict
    origin: dict
    snapshots: dict
    events: list
    evidence: dict = field(default_factory=dict)

    def cite(self, kind: str, key: str, text: str) -> str:
        """Register one evidence item (with provenance) and return its id."""
        base_kind = {'Readiness': 'Task', 'HandoffState': 'Handoff'}.get(kind, kind)
        src = self.origin.get((base_kind, key)) or self.origin.get((kind, key))
        for eid, item in self.evidence.items():
            if (item['kind'], item['key'], item['text']) == (kind, key, text):
                return eid
        eid = f'E{len(self.evidence) + 1}'
        self.evidence[eid] = {'id': eid, 'kind': kind, 'key': key, 'text': text, 'source_id': src,
                              'snapshot_id': self.snapshots.get(src)}
        return eid

    def of(self, kind: str) -> dict:
        return {k: f for (kd, k), f in self.state.items() if kd == kind}


def build_context(conn_ctl, conn_data, user: dict, project_id: str, now: datetime) -> Context:
    entry = next((e for e in control.registry(conn_ctl) if e['project_id'] == project_id), None)
    role = conn_ctl.execute('SELECT p.role FROM user_projects p JOIN users u ON u.id = p.user_id WHERE p.user_id = ? AND p.project_id = ? '
                            'AND u.active = 1', (user.get('id'), project_id)).fetchone()
    if entry is None or role is None:
        raise PermissionError(project_id)  # no project role: no context at all
    scope = acl.scope_for(entry, role[0])
    moment = store.utc_stamp(now)
    ps = connect.project_state(conn_data, entry, moment)
    state = acl.filter_state(ps['state'] or {}, scope)
    raw = {k: v for k, v in ps['raw'].items() if k in state}
    events = []
    for eid, etype, kind, key, fld, old, new, at in conn_data.execute(
            "SELECT id, event_type, entity_kind, entity_key, coalesce(field, ''), coalesce(old_value, ''), coalesce(new_value, ''), created_at "
            'FROM change_events WHERE project_id = ? AND created_at <= ? ORDER BY id DESC LIMIT 200', (project_id, moment)):
        base = {'Readiness': 'Task', 'HandoffState': 'Handoff'}.get(kind, kind)
        if scope.is_pm or (base, key) in state or (kind, key) in state:
            events.append({'id': eid, 'type': etype, 'kind': kind, 'key': key, 'field': fld, 'old': old, 'new': new, 'at': at})
    return Context(project_id, role[0], scope, reports.warsaw(now).date(), ps['status'], [ps['primary'], *ps['sources']], state, raw,
                   ps['origin'], {u['source_id']: u.get('snapshot_id') for u in ps['used']}, events)


# --- answer composition ----------------------------------------------------------------------------------------

@dataclass
class Answer:
    provider: str
    intent: str
    lines: list
    evidence_ids: list
    actions: list = field(default_factory=list)
    notes: list = field(default_factory=list)


class Provider:
    name = 'base'
    label = ''
    is_llm = False

    def answer(self, question: str, ctx: Context, lang: str = 'pl') -> Answer:
        raise NotImplementedError


INTENTS = (  # (intent, keyword patterns PL/EN) — checked in order; the first match wins
    ('client_reply', r'szkic odpowiedzi|odpowied\w* klient|reply to (the )?client|client reply|draft (a )?reply'),
    ('manager_report', r'raport|report|podsumowani|summary'),
    ('stale', r'nieaktual|aktualno|stale|fresh|źród\w* danych|data sources?'),
    ('changes', r'zmieni\w*|zmian|what changed|changes|since last'),
    ('overdue', r'opóźni|opozni|po terminie|overdue|delayed|late'),
    ('materials', r'materiał|material|brakuje|shortage|dostaw|delivery|eta'),
    ('blocks', r'blokuj|blokad|block|zagroż|at risk|ryzyk|risk'),
    ('who_waits', r'kto czeka|who is waiting|waiting for (my|us)|czeka na m[óo]j'),
    ('waiting_docs', r'jakie dokumenty czekam|czekam na|dokument|documentation|documents|rewizj|revision'),
    ('handoffs', r'przekaza|handoff'),
    ('io', r'\bi/?o\b|sygna|signal|lista i'),
    ('devices', r'urządze|urzadze|device|equipment|silnik|zawór|tag'),
    ('today', r'dzisiaj|dziś|today|do zrobienia|to do|moje zadania|my tasks|termin|deadline'),
)


def classify(question: str) -> str:
    q = question.casefold()
    for intent, pattern in INTENTS:
        if re.search(pattern, q):
            return intent
    return 'unknown'


class DeterministicProvider(Provider):
    name = 'deterministic'
    label = 'Lokalny asystent regułowy (bez modelu LLM)'

    def answer(self, question: str, ctx: Context, lang: str = 'pl') -> Answer:
        intent = classify(question)
        handler = getattr(self, f'_{intent}', None)
        lines, actions = handler(ctx, question) if handler else ([LIMITATION], [])
        notes = []
        if ctx.completeness != 'FULL':
            notes.append(f'Dane niepełne (stan: {ctx.completeness}) — brak pozycji w odpowiedzi nie oznacza braku problemu.')
        return Answer(self.name, intent, lines, sorted(ctx.evidence, key=lambda e: int(e[1:])), actions, notes)

    # helpers
    @staticmethod
    def _none(what: str, ctx: Context) -> str:
        suffix = '' if ctx.completeness == 'FULL' else ' Część źródeł jest niedostępna lub nieaktualna — wynik może być niepełny.'
        return f'Nie znaleziono {what} w danych dostępnych dla Twojej roli.' + suffix

    def _task_line(self, ctx: Context, tid: str, extra: str = '') -> str:
        t = ctx.state.get(('Task', tid), {})
        r = ctx.state.get(('Readiness', tid), {})
        eid = ctx.cite('Task', tid, f"{t.get('status', '')} · termin {t.get('due_date') or 'brak'} · {t.get('department', '')}")
        rid = ctx.cite('Readiness', tid, r.get('readiness', '')) if r else None
        return (f"{tid} {t.get('title', '')} — {t.get('status', '')}, termin {t.get('due_date') or 'brak'}, gotowość "
                f"{r.get('readiness', 'brak danych')}{extra} [{eid}{', ' + rid if rid else ''}]")

    def _mine(self, ctx: Context) -> list[str]:
        return [t for t, f in ctx.of('Task').items() if ctx.scope.is_pm or f.get('department') in ctx.scope.departments]

    def _today(self, ctx: Context, q: str):
        horizon = (ctx.today + timedelta(days=3)).isoformat()
        rows = sorted((f.get('due_date') or '9999', t) for t in self._mine(ctx) for f in [ctx.state[('Task', t)]]
                      if f.get('status') != 'DONE' and (f.get('due_date') or '9999') <= horizon)
        if not rows:
            return [self._none('zadań z terminem do 3 dni', ctx)], []
        return [f'Zadania do wykonania (termin do {horizon}):'] + [self._task_line(ctx, t) for _, t in rows], []

    def _overdue(self, ctx: Context, q: str):
        today = ctx.today.isoformat()
        rows = sorted((f['due_date'], t) for t, f in ctx.of('Task').items() if f.get('status') != 'DONE' and f.get('due_date') and f['due_date'] < today)
        if not rows:
            return [self._none('opóźnionych zadań', ctx)], []
        return ['Zadania po terminie:'] + [self._task_line(ctx, t) for _, t in rows], []

    def _waiting_on(self, ctx: Context, tid: str) -> list[str]:
        out = []
        for item in filter(None, ctx.state.get(('Readiness', tid), {}).get('waiting_on', '').split(',')):
            kind, _, key = item.partition(':')
            if kind == 'material' and ('Material', key) in ctx.state:
                m = ctx.state[('Material', key)]
                eid = ctx.cite('Material', key, f"{m.get('status', '')} · ETA {m.get('eta') or 'brak'}")
                out.append(f"materiał {key} {m.get('description', '')}: {m.get('status', '')}, ETA {m.get('eta') or 'brak'} [{eid}]")
            elif kind == 'handoff' and ('HandoffState', key) in ctx.state:
                h = ctx.state[('HandoffState', key)]
                eid = ctx.cite('HandoffState', key, f"{h.get('status')} · {h.get('doc_id', '')} rew. {h.get('revision', '')}")
                out.append(f"przekazanie {key} od {h.get('from_department')}: {h.get('status')} [{eid}]")
            elif kind == 'task' and ('Task', key) in ctx.state:
                t = ctx.state[('Task', key)]
                eid = ctx.cite('Task', key, f"{t.get('status', '')} · termin {t.get('due_date') or 'brak'}")
                out.append(f"zadanie {key} ({t.get('department', '')}): {t.get('status', '')}, termin {t.get('due_date') or 'brak'} [{eid}]")
            else:
                out.append('pozycja poza Twoim zakresem danych (bez szczegółów)')
        return out

    def _blocks(self, ctx: Context, q: str):
        depts = {d for d in ((ctx.state and {f.get('department') for f in ctx.of('Task').values()}) or set()) if d and d.casefold()[:5] in q.casefold()}
        tasks = [t for t, f in ctx.of('Task').items() if (not depts or f.get('department') in depts)
                 and ctx.state.get(('Readiness', t), {}).get('readiness') in ('BLOCKED', 'AT_RISK', 'WAITING')]
        if not tasks:
            return [self._none('zablokowanych ani zagrożonych zadań' + (f" działu {', '.join(sorted(depts))}" if depts else ''), ctx)], []
        lines = ['Blokady i ryzyka' + (f" ({', '.join(sorted(depts))})" if depts else '') + ':']
        for t in sorted(tasks, key=lambda t: ({'BLOCKED': 0, 'AT_RISK': 1}.get(ctx.state[('Readiness', t)]['readiness'], 2), t)):
            lines.append(self._task_line(ctx, t))
            lines += [f'  — czeka na: {w}' for w in self._waiting_on(ctx, t)]
        return lines, []

    def _materials(self, ctx: Context, q: str):
        tasks = ctx.of('Task')
        rows = []
        for mid, m in sorted(ctx.of('Material').items()):
            due = tasks.get(m.get('task_id', ''), {}).get('due_date') or ''
            reason = ('brak (SHORTAGE)' if m.get('status') == 'SHORTAGE' else 'ETA po terminie zadania' if m.get('eta') and due and m['eta'] > due
                      else 'ETA minęła' if m.get('eta') and m['eta'] < ctx.today.isoformat() and m.get('status') != 'DELIVERED'
                      else 'brak ETA' if not m.get('eta') and m.get('status') != 'DELIVERED' else '')
            if reason:
                eid = ctx.cite('Material', mid, f"{m.get('status', '')} · ETA {m.get('eta') or 'brak'} · zadanie {m.get('task_id', '')}")
                rows.append(f"{mid} {m.get('description', '')}: {reason} (ETA {m.get('eta') or 'brak'}, zadanie {m.get('task_id', '')} termin {due or 'brak'}) [{eid}]")
        return (['Materiały wymagające uwagi:'] + rows) if rows else [self._none('braków materiałowych', ctx)], []

    def _devices(self, ctx: Context, q: str):
        items = ctx.of('Equipment')
        named = [k for k in items if k.casefold() in q.casefold()]
        rows = []
        for k in sorted(named or items)[:20]:
            e = items[k]
            eid = ctx.cite('Equipment', k, ', '.join(f'{f}={v}' for f, v in sorted(e.items())))
            ios = [io for io, f in ctx.of('IOPoint').items() if f.get('device') == k]
            rows.append(f"{k} {e.get('name', e.get('description', ''))} — szafa {e.get('cabinet', 'brak')}; sygnały I/O: {', '.join(sorted(ios)) or 'brak'} [{eid}]")
        return (['Urządzenia:'] + rows) if rows else [self._none('urządzeń', ctx)], []

    def _io(self, ctx: Context, q: str):
        rows = []
        for k, f in sorted(ctx.of('IOPoint').items())[:40]:
            eid = ctx.cite('IOPoint', k, ', '.join(f'{n}={v}' for n, v in sorted(f.items())))
            rows.append(f"{k}: urządzenie {f.get('device', 'brak')}, {f.get('signal', '')} {f.get('cabinet', '')} kanał {f.get('channel', '')} [{eid}]")
        return (['Lista I/O:'] + rows) if rows else [self._none('punktów listy I/O', ctx)], []

    def _waiting_docs(self, ctx: Context, q: str):
        rows = []
        for hid, h in sorted(ctx.of('HandoffState').items()):
            if (ctx.scope.is_pm or h.get('to_department') in ctx.scope.departments) and h.get('status') != 'ACCEPTED':
                doc = ctx.state.get(('Document', h.get('doc_id', '')), {})
                eid = ctx.cite('HandoffState', hid, f"{h.get('status')} · {h.get('doc_id', '')} rew. {h.get('revision', '')}")
                rows.append(f"{h.get('doc_id') or h.get('source_task_id')} {doc.get('title', '')} od {h.get('from_department')}: {h.get('status')}"
                            f"{' rew. ' + h['revision'] if h.get('revision') else ''} [{eid}]")
        return (['Dokumentacja, na którą czekasz:'] + rows) if rows else [self._none('oczekujących przekazań dokumentacji', ctx)], []

    _handoffs = _waiting_docs

    def _who_waits(self, ctx: Context, q: str):
        rows = []
        for hid, h in sorted(ctx.of('HandoffState').items()):
            if (ctx.scope.is_pm or h.get('from_department') in ctx.scope.departments) and h.get('status') != 'ACCEPTED':
                eid = ctx.cite('HandoffState', hid, f"{h.get('status')} → {h.get('to_department')}")
                rows.append(f"{h.get('to_department')} czeka na {h.get('doc_id') or h.get('source_task_id')} ({h.get('status')}) [{eid}]")
        mine = set(self._mine(ctx))
        for dep in ctx.of('Dependency').values():
            t = dep.get('task_id')
            if dep.get('depends_on_task_id') in mine and t in ctx.of('Task') and ctx.state[('Task', dep['depends_on_task_id'])].get('status') != 'DONE':
                rows.append(self._task_line(ctx, t, extra=f" — zależy od {dep['depends_on_task_id']}"))
        return (['Kto czeka na Twój dział:'] + rows) if rows else [self._none('działów oczekujących na Twoje rezultaty', ctx)], []

    def _stale(self, ctx: Context, q: str):
        rows = []
        for s in ctx.sources:
            ok = s.get('status') == 'AVAILABLE' and s.get('usable', True)
            rows.append(f"{s.get('name') or s['source_id']}: {'aktualne' if ok else s.get('status')}"
                        f"{' (' + s['error_code'] + ')' if s.get('error_code') else ''}, ostatnia walidacja {s.get('last_valid_as_of') or 'brak'}")
        return [f'Kompletność danych projektu: {ctx.completeness}.'] + rows, []

    def _changes(self, ctx: Context, q: str):
        if not ctx.events:
            return [self._none('zmian', ctx)], []
        last = ctx.events[0]['at'][:10]
        rows = []
        for e in [e for e in ctx.events if e['at'][:10] == last][:25]:
            eid = ctx.cite(e['kind'], e['key'], f"{e['type']} {e['field']}: {e['old']} → {e['new']}")
            rows.append(f"{e['at']} {e['type']} {e['kind']} {e['key']}{' ' + e['field'] + ': ' + e['old'] + ' → ' + e['new'] if e['field'] else ''} [{eid}]")
        return [f'Zmiany z ostatniego dnia aktualizacji ({last}):'] + rows, []

    def _manager_report(self, ctx: Context, q: str):
        tasks = ctx.of('Task')
        readiness = [r.get('readiness') for r in ctx.of('Readiness').values()]
        lines = [f'Raport ({"pełny zakres projektu" if ctx.scope.is_pm else "zakres Twojej roli"}), {ctx.today.isoformat()}, dane: {ctx.completeness}.',
                 f"Zadania: {len(tasks)}, ukończone {sum(f.get('status') == 'DONE' for f in tasks.values())}, zablokowane {readiness.count('BLOCKED')}, "
                 f"zagrożone {readiness.count('AT_RISK')}, oczekujące {readiness.count('WAITING')}."]
        for title, (part, _) in (('Opóźnienia', self._overdue(ctx, q)), ('Materiały', self._materials(ctx, q)), ('Blokady', self._blocks(ctx, q))):
            lines.append(f'{title}:')
            lines += [f'  {p}' for p in part[1:] or part]
        return lines, [{'type': 'OPEN_VIEW', 'label': 'Pełny raport dzienny', 'href': f'/p/{ctx.project_id}/reports'}]

    def _client_reply(self, ctx: Context, q: str):
        if not ctx.scope.is_pm:
            return ['Szkic odpowiedzi dla klienta przygotowuje kierownik projektu (Centrum korespondencji / Zatwierdzenia).'], []
        lang = 'en' if re.search(r'english|angiel|\ben\b', q.casefold()) else 'pl'
        return [f'Szkic odpowiedzi ({lang.upper()}) powstaje wyłącznie z zatwierdzonych faktów publicznych. Utwórz sprawę — '
                'treść zobaczysz, poprawisz i zatwierdzisz w Centrum zatwierdzania; nic nie zostanie wysłane.'], \
            [{'type': 'CREATE_CLIENT_REPLY_CASE', 'label': f'Utwórz szkic odpowiedzi ({lang.upper()}) do zatwierdzenia', 'lang': lang}]


class MockProvider(Provider):
    """Test double for the provider pipeline — clearly labelled, cites nothing it was not given."""
    name = 'mock'
    label = 'MOCK — dostawca testowy (nie jest modelem LLM)'

    def answer(self, question: str, ctx: Context, lang: str = 'pl') -> Answer:
        first = next(iter(sorted(ctx.state)), None)
        eid = ctx.cite(first[0], first[1], 'przykładowy dowód') if first else None
        return Answer(self.name, 'mock', ['[MOCK] Odpowiedź testowa potoku asystenta.'], [eid] if eid else [])


class ExternalLLMProvider(Provider):
    """Interface of a future LLM provider (separately billed API). Not configured, never called in this stage."""
    name = 'external-llm'
    label = 'Zewnętrzny model LLM — nieaktywny (wymaga decyzji, budżetu i konfiguracji poza repozytorium)'
    is_llm = True

    def answer(self, question: str, ctx: Context, lang: str = 'pl') -> Answer:
        raise RuntimeError('LLM_PROVIDER_NOT_CONFIGURED')


PROVIDERS = {p.name: p for p in (DeterministicProvider(), MockProvider(), ExternalLLMProvider())}


ENTITY_TOKEN = re.compile(r'\b[A-Z][A-Z0-9]{0,5}-[A-Z0-9][A-Z0-9-]{0,20}\b')
EVIDENCE_REF = re.compile(r'\bE\d{1,4}\b')
VIEW_PATHS = ('dashboard', 'project', 'my-tasks', 'flow', 'documents', 'cards', 'notifications', 'reports', 'history', 'assistant', 'reminders')
FRESHNESS_NOTE = 'Dane niepełne'


def validate(answer: Answer, ctx: Context) -> Answer:
    """S08 output contract (for every provider, an LLM included — it is never a source of truth):
    format and sizes; every cited evidence id exists in the AUTHORISED context; every line that names a project record
    cites evidence and names only records of this authorised context (no other project, no out-of-scope record);
    incomplete data always carries a freshness note; actions only from the allow-list with validated parameters and the
    permissions of the current role. Violations raise ValueError (the caller falls back to a labelled refusal)."""
    if not isinstance(answer.lines, list) or len(answer.lines) > 200 or any(not isinstance(x, str) or len(x) > 2000 for x in answer.lines):
        raise ValueError('ANSWER_FORMAT_INVALID')
    if any(not isinstance(e, str) or e not in ctx.evidence for e in answer.evidence_ids):
        raise ValueError('EVIDENCE_NOT_IN_CONTEXT')
    known = {k for (_, k) in ctx.state} | {ctx.project_id}
    for line in answer.lines:
        cited = EVIDENCE_REF.findall(line)
        if any(c not in ctx.evidence for c in cited):
            raise ValueError('EVIDENCE_NOT_IN_CONTEXT')
        tokens = [t for t in ENTITY_TOKEN.findall(line) if not t.startswith(ctx.project_id)]
        if any(t not in known for t in tokens):
            raise ValueError('UNKNOWN_OR_UNAUTHORISED_RECORD')
        if tokens and not cited:
            raise ValueError('CLAIM_WITHOUT_EVIDENCE')
    if ctx.completeness != 'FULL' and not any(FRESHNESS_NOTE in n for n in answer.notes):
        answer.notes.append(f'{FRESHNESS_NOTE} (stan: {ctx.completeness}) — brak pozycji w odpowiedzi nie oznacza braku problemu.')
    actions = []
    for a in answer.actions:
        if not isinstance(a, dict):
            continue
        if a.get('type') == 'CREATE_CLIENT_REPLY_CASE' and a.get('lang') in ('pl', 'en') and ctx.scope.is_pm:
            actions.append({'type': a['type'], 'lang': a['lang'], 'label': str(a.get('label', ''))[:120]})
        elif a.get('type') == 'OPEN_VIEW' and re.fullmatch(rf'/p/{re.escape(ctx.project_id)}/({"|".join(VIEW_PATHS)})', str(a.get('href', ''))):
            actions.append({'type': 'OPEN_VIEW', 'href': a['href'], 'label': str(a.get('label', ''))[:120]})
    answer.actions = actions
    return answer


def _retention(conn_ctl, now: datetime) -> None:
    days = settings(conn_ctl).get('history_retention_days', 30)
    conn_ctl.execute('DELETE FROM copilot_messages WHERE at < ?', (store.utc_stamp(now - timedelta(days=days)),))


def ask(conn_ctl, conn_data, user: dict, project_id: str, question: str, now: datetime) -> tuple[Answer, Context]:
    question = question.strip()[:500]
    ctx = build_context(conn_ctl, conn_data, user, project_id, now)
    provider = PROVIDERS.get(settings(conn_ctl)['provider'], PROVIDERS['deterministic'])
    if provider.is_llm:
        provider = PROVIDERS['deterministic']  # a not-configured LLM is never used; the UI says which provider answered
    answer = validate(provider.answer(question, ctx), ctx)
    _retention(conn_ctl, now)
    conn_ctl.execute('INSERT INTO copilot_messages (user_id, project_id, question, intent, provider, answer_json, at, role) VALUES (?, ?, ?, ?, ?, ?, ?, ?)',
                     (user['id'], project_id, question, answer.intent, answer.provider,
                      json.dumps({'lines': answer.lines, 'evidence': [ctx.evidence[e] for e in answer.evidence_ids],
                                  'actions': answer.actions, 'notes': answer.notes, 'completeness': ctx.completeness}, ensure_ascii=False),
                      store.utc_stamp(now), ctx.role))
    return answer, ctx


HIDDEN = 'Odpowiedź ukryta: Twoje uprawnienia lub dane zmieniły się od czasu tej rozmowy (cytowane rekordy nie są już dostępne dla Twojej roli).'


def history(conn_ctl, conn_data, user: dict, project_id: str, now: datetime, limit: int = 20) -> list[dict]:
    """S04: history is re-authorised on every read — current role required; an answer is shown only if it was given to
    the SAME role and every cited record is still visible to the user now; expired entries are removed (retention)."""
    ctx = build_context(conn_ctl, conn_data, user, project_id, now)  # PermissionError without a current role
    _retention(conn_ctl, now)
    rows = conn_ctl.execute('SELECT question, intent, provider, answer_json, at, role FROM copilot_messages WHERE user_id = ? AND project_id = ? '
                            'ORDER BY id DESC LIMIT ?', (user['id'], project_id, limit)).fetchall()
    out = []
    for q, i, p, a, at, role in reversed(rows):
        data = json.loads(a)
        visible = role == ctx.role and all((e['kind'], e['key']) in ctx.state for e in data.get('evidence', []))
        item = {'question': q, 'intent': i, 'provider': PROVIDERS.get(p, PROVIDERS['deterministic']).label, 'at': at, **data}
        if not visible:
            item.update(lines=[HIDDEN], evidence=[], actions=[], notes=[], hidden=True)
        out.append(item)
    return out


def clear_history(conn_ctl, user: dict, project_id: str) -> int:
    """A user deletes his/her own conversation in one project (other users and projects are untouched)."""
    return conn_ctl.execute('DELETE FROM copilot_messages WHERE user_id = ? AND project_id = ?', (user['id'], project_id)).rowcount


# --- client reply drafts (shared with the Mail Center) ---------------------------------------------------------

def client_reply_draft(conn_ctl, conn_data, project_id: str, lang: str, now: datetime, subject: str = 'Status projektu') -> dict:
    """External draft from APPROVED PUBLIC facts only (P00 composer); internal fields can never reach it."""
    entry = next((e for e in control.registry(conn_ctl) if e['project_id'] == project_id), None)
    if entry is None:
        raise ValueError('UNKNOWN_PROJECT')
    as_of = reports.warsaw(now).date()
    try:
        snapshot_id, sha, facts = store.current_public_facts(conn_data, project_id, entry['workbook'], as_of)
    except store.StoreError as exc:
        return {'decision': 'MANUAL_REVIEW', 'reason': exc.code, 'draft': None, 'facts': []}
    result = core.compose(entry, sha, facts, {'language': lang, 'subject': subject, 'body': '', 'sender': '', 'message_id': ''}, as_of)
    return {**result, 'facts': facts, 'snapshot_id': snapshot_id}


def create_client_reply_case(conn_ctl, conn_data, user: dict, project_id: str, lang: str, now: datetime, recipients: list | None = None,
                             origin: str | None = None, subject: str = 'Status projektu', config: dict | None = None,
                             mail: dict | None = None, dedup_key: str | None = None) -> str:
    from . import approvals
    draft = client_reply_draft(conn_ctl, conn_data, project_id, lang, now, subject)
    if not draft.get('draft'):
        raise approvals.ApprovalError(f"Brak zatwierdzonych, aktualnych faktów publicznych ({draft.get('reason')}) — szkic wymaga ręcznej obsługi.")
    items = [('Task', f.task_id, ['public_summary', 'public_status', 'public_due_date']) for f in draft['facts']]
    return approvals.create(conn_ctl, conn_data, project_id=project_id, case_type='CLIENT_REPLY', origin=origin or f"user:{user['username']}",
                            title=f'Odpowiedź do klienta ({lang.upper()}): {subject}', body=draft['draft'], language=lang,
                            rationale='Szkic z zatwierdzonych faktów publicznych (bez pól wewnętrznych). Zatwierdzenie nie wysyła wiadomości.',
                            items=items, recipients=recipients or [],
                            operation={'type': 'SEND_EMAIL_DRAFT_ONLY', 'send_enabled': False, **(mail or {})}, dedup_key=dedup_key,
                            approver_roles=['PROJECT_MANAGER'], actor=user if origin is None else None, config=config, now=now)


# --- AI provider configuration (no secrets) ---------------------------------------------------------------------

def settings(conn_ctl) -> dict:
    keys = ('provider', 'model', 'mode', 'timeout_s', 'context_limit', 'monthly_budget', 'updated_at', 'updated_by', 'history_retention_days')
    return dict(zip(keys, conn_ctl.execute(f'SELECT {", ".join(keys)} FROM ai_settings WHERE id = 1').fetchone()))


def save_settings(conn_ctl, actor: dict, form: dict, now: datetime) -> None:
    control.require_admin(actor)
    provider = form.get('provider', 'deterministic')
    if provider not in PROVIDERS:
        raise ValueError('Nieznany dostawca.')
    model = str(form.get('model', '')).strip()[:80]
    if re.search(r'(sk-|key|secret|token|password|hasło)', model, re.I):
        raise ValueError('Pole modelu nie może zawierać sekretów — klucze nigdy nie są zapisywane w aplikacji ani repozytorium.')
    try:
        timeout, limit, budget = int(form.get('timeout_s', 20)), int(form.get('context_limit', 60)), int(form.get('monthly_budget', 0))
    except ValueError as exc:
        raise ValueError('Limity muszą być liczbami.') from exc
    if not (1 <= timeout <= 120 and 10 <= limit <= 500 and 0 <= budget <= 100000):
        raise ValueError('Zakresy: limit czasu 1–120 s, kontekst 10–500 pozycji, budżet 0–100000.')
    with control._tx(conn_ctl, actor):
        conn_ctl.execute('UPDATE ai_settings SET provider = ?, model = ?, timeout_s = ?, context_limit = ?, monthly_budget = ?, updated_at = ?, '
                         'updated_by = ? WHERE id = 1', (provider, model, timeout, limit, budget, store.utc_stamp(now), actor['username']))
        control.audit(conn_ctl, actor, 'AI_SETTINGS_CHANGED', new={'provider': provider, 'model': model, 'timeout_s': timeout,
                                                                   'context_limit': limit, 'monthly_budget': budget})
