"""Sprint 10 / ETAP G: organisation dictionaries — company vocabulary on top of the built-in defaults.

Content of one version (control DB, `dictionary_versions`; one ACTIVE at a time, drafts editable, history immutable):
    {"headers":      {"<Kind>": {"<field>": ["Nr aparatu", ...]}},   Excel Connect column names (proposals only)
     "statuses":     {"<Kind>": {"w drodze": "ORDERED"}},             Material / Document / Change status words
     "test_results": {"OK z uwagami": "PASSED"},                      FAT/SAT: NOT_STARTED, PASSED, FAILED, BLOCKED, UNKNOWN
     "departments":  {"EL": "Elektryka"},                             department aliases in source columns
     "overrides":    ["test_results:ok", "statuses:Material:brak", "headers:Equipment:tag"]}

Rules:
- built-in values stay; an entry that would CHANGE a built-in meaning is a conflict unless listed in "overrides"
  (an explicit, audited decision); two meanings for one word in one place is always a conflict;
- headers, statuses and department aliases only change NEW proposals of the simple Excel Connect — data already
  approved changes only through the regular preview and approval of a new import;
- FAT/SAT results are classified when shown: activation shows the impact (counts per project, no record contents) first,
  and views name the dictionary version used; unrecognised text is still shown verbatim.
"""
from __future__ import annotations

import json
import re
import sqlite3
from datetime import datetime

from . import control

CATEGORIES = ('headers', 'statuses', 'test_results', 'departments')
TEST_TARGETS = {'NOT_STARTED': 'NOT_RUN', 'PASSED': 'PASSED', 'FAILED': 'FAILED', 'BLOCKED': 'BLOCKED', 'UNKNOWN': 'NO_DATA'}
TEST_LABELS = {'NOT_STARTED': 'nieprzeprowadzony', 'PASSED': 'zaliczony', 'FAILED': 'niezaliczony', 'BLOCKED': 'zablokowany', 'UNKNOWN': 'brak danych'}
FIELD_NAME = re.compile(r'[a-z][a-z0-9_]{0,39}')
MAX_ENTRIES = 2000


class DictionaryError(ValueError):
    pass


def norm(word) -> str:
    return re.sub(r'\s+', ' ', str(word or '')).strip().casefold().rstrip('.!;:')


def empty() -> dict:
    return {'headers': {}, 'statuses': {}, 'test_results': {}, 'departments': {}, 'overrides': []}


# --- validation and conflicts -----------------------------------------------------------------------------------------

def _builtin_test(word: str) -> str | None:
    from .workspace import _TEST_LOOKUP
    return _TEST_LOOKUP.get(norm(word))


def _builtin_status(word: str) -> str | None:
    from .connect import STATUS_WORDS
    return STATUS_WORDS.get(norm(word))


def _builtin_header(kind: str, synonym: str) -> list[str]:
    from .connect import _match, _vocabulary
    level, fields = _match(synonym, _vocabulary(kind))
    return fields if level == 'EXACT' else []


def check(conn: sqlite3.Connection, content: dict) -> tuple[dict, list[str]]:
    """Clean content + conflicts (empty list = may be activated). Structural errors raise DictionaryError."""
    from .connect import ENUMS, FIELDS_BY_KIND
    if not isinstance(content, dict):
        raise DictionaryError('Słownik musi być obiektem.')
    clean, conflicts = empty(), []
    overrides = {str(o) for o in content.get('overrides') or []}
    clean['overrides'] = sorted(overrides)
    total = 0
    for kind, fields in (content.get('headers') or {}).items():
        if kind not in FIELDS_BY_KIND:
            raise DictionaryError(f'Nieznany rodzaj źródła: {kind}.')
        seen: dict[str, str] = {}
        for field, synonyms in fields.items():
            if not FIELD_NAME.fullmatch(field):
                raise DictionaryError(f'Nieprawidłowa nazwa pola: {field}.')
            for syn in synonyms:
                n = norm(syn)
                if not n:
                    continue
                total += 1
                if n in seen and seen[n] != field:
                    conflicts.append(f'Nagłówek „{syn}” ({kind}) wskazuje dwa pola: {seen[n]} i {field}.')
                seen[n] = field
                builtin = _builtin_header(kind, syn)
                if builtin and field not in builtin and f'headers:{kind}:{n}' not in overrides:
                    conflicts.append(f'Nagłówek „{syn}” ({kind}) ma wbudowane znaczenie {builtin[0]} — zmiana na {field} wymaga świadomego nadpisania.')
                clean['headers'].setdefault(kind, {}).setdefault(field, [])
                if syn.strip() not in clean['headers'][kind][field]:
                    clean['headers'][kind][field].append(syn.strip())
    for kind, words in (content.get('statuses') or {}).items():
        allowed = ENUMS.get((kind, 'status'))
        if not allowed:
            raise DictionaryError(f'Rodzaj {kind} nie ma słownika statusów (Material, Document, Change).')
        seen = {}
        for word, target in words.items():
            n = norm(word)
            if target not in allowed:
                raise DictionaryError(f'Status {target} nie należy do {kind}: {", ".join(allowed)}.')
            total += 1
            if n in seen and seen[n] != target:
                conflicts.append(f'Status „{word}” ({kind}) ma dwa znaczenia: {seen[n]} i {target}.')
            seen[n] = target
            builtin = _builtin_status(word)
            if builtin and builtin != target and f'statuses:{kind}:{n}' not in overrides:
                conflicts.append(f'Status „{word}” ma wbudowane znaczenie {builtin} — zmiana na {target} wymaga świadomego nadpisania.')
            clean['statuses'].setdefault(kind, {})[word.strip()] = target
    seen = {}
    for word, target in (content.get('test_results') or {}).items():
        n = norm(word)
        if target not in TEST_TARGETS:
            raise DictionaryError(f'Wynik testu {target}: dozwolone {", ".join(TEST_TARGETS)}.')
        total += 1
        if n in seen and seen[n] != target:
            conflicts.append(f'Wynik „{word}” ma dwa znaczenia: {seen[n]} i {target}.')
        seen[n] = target
        builtin = _builtin_test(word)
        if builtin and builtin != TEST_TARGETS[target] and f'test_results:{n}' not in overrides:
            conflicts.append(f'Wynik „{word}” ma wbudowane znaczenie {builtin} — zmiana na {target} wymaga świadomego nadpisania.')
        clean['test_results'][word.strip()] = target
    names = {d['name'] for d in control.departments(conn, active_only=True)}
    seen = {}
    for alias, target in (content.get('departments') or {}).items():
        if target not in names:
            raise DictionaryError(f'Dział „{target}” nie istnieje w organizacji.')
        n = norm(alias)
        total += 1
        if n in seen and seen[n] != target:
            conflicts.append(f'Skrót „{alias}” wskazuje dwa działy: {seen[n]} i {target}.')
        seen[n] = target
        clean['departments'][alias.strip()] = target
    if total > MAX_ENTRIES:
        raise DictionaryError(f'Słownik może mieć najwyżej {MAX_ENTRIES} wpisów.')
    return clean, sorted(set(conflicts))


# --- versions ---------------------------------------------------------------------------------------------------------

COLUMNS = ('id', 'version', 'content_json', 'state', 'comment', 'restored_from', 'created_by', 'created_at', 'activated_by', 'activated_at')


def versions(conn: sqlite3.Connection) -> list[dict]:
    try:
        rows = conn.execute(f'SELECT {", ".join(COLUMNS)} FROM dictionary_versions ORDER BY version DESC').fetchall()
    except sqlite3.OperationalError:
        return []
    out = []
    for r in rows:
        v = dict(zip(COLUMNS, r))
        v['content'] = json.loads(v.pop('content_json'))
        v['entries'] = count(v['content'])
        out.append(v)
    return out


def count(content: dict) -> int:
    return (sum(len(s) for f in content.get('headers', {}).values() for s in f.values()) + sum(len(w) for w in content.get('statuses', {}).values())
            + len(content.get('test_results', {})) + len(content.get('departments', {})))


def active(conn: sqlite3.Connection) -> dict:
    """The ACTIVE version: {'version': n or None, 'content': {...}}."""
    try:
        row = conn.execute("SELECT version, content_json FROM dictionary_versions WHERE state = 'ACTIVE'").fetchone()
    except sqlite3.OperationalError:
        row = None
    return {'version': row[0], 'content': json.loads(row[1])} if row else {'version': None, 'content': empty()}


def get_version(conn: sqlite3.Connection, version: int) -> dict:
    v = next((x for x in versions(conn) if x['version'] == version), None)
    if v is None:
        raise DictionaryError('Nie ma takiej wersji słownika.')
    return v


def new_draft(conn: sqlite3.Connection, actor: dict, base_version: int | None = None, comment: str = '') -> int:
    """A new editable draft — a copy of the active version, or of an older one (restore)."""
    control.require_admin(actor)
    content = get_version(conn, base_version)['content'] if base_version else active(conn)['content']
    with control._tx(conn, actor):
        number = (conn.execute('SELECT max(version) FROM dictionary_versions').fetchone()[0] or 0) + 1
        conn.execute('INSERT INTO dictionary_versions (version, content_json, state, comment, restored_from, created_by, created_at) '
                     "VALUES (?, ?, 'DRAFT', ?, ?, ?, ?)", (number, json.dumps(content, ensure_ascii=False), comment.strip()[:200],
                                                           base_version, actor['username'], control._now()))
        control.audit(conn, actor, 'DICTIONARY_DRAFT_CREATED', target=f'v{number}', new={'from': base_version, 'restore': base_version is not None})
    return number


def update_draft(conn: sqlite3.Connection, actor: dict, version: int, content: dict) -> list[str]:
    control.require_admin(actor)
    v = get_version(conn, version)
    if v['state'] != 'DRAFT':
        raise DictionaryError('Zmieniać można tylko wersję roboczą — aktywne i archiwalne wersje są niezmienne.')
    clean, conflicts = check(conn, content)
    with control._tx(conn, actor):
        conn.execute("UPDATE dictionary_versions SET content_json = ? WHERE version = ? AND state = 'DRAFT'", (json.dumps(clean, ensure_ascii=False), version))
        control.audit(conn, actor, 'DICTIONARY_DRAFT_CHANGED', target=f'v{version}', new={'entries': count(clean), 'conflicts': len(conflicts)})
    return conflicts


def add_entry(conn: sqlite3.Connection, actor: dict, version: int, category: str, word: str, target: str, kind: str = '',
              override: bool = False) -> list[str]:
    content = json.loads(json.dumps(get_version(conn, version)['content']))
    word = (word or '').strip()
    if not word or len(word) > 80:
        raise DictionaryError('Podaj słowo lub nagłówek (do 80 znaków).')
    if category == 'headers':
        content['headers'].setdefault(kind, {}).setdefault(target, [])
        if word not in content['headers'][kind][target]:
            content['headers'][kind][target].append(word)
        key = f'headers:{kind}:{norm(word)}'
    elif category == 'statuses':
        content['statuses'].setdefault(kind, {})[word] = target
        key = f'statuses:{kind}:{norm(word)}'
    elif category == 'test_results':
        content['test_results'][word] = target
        key = f'test_results:{norm(word)}'
    elif category == 'departments':
        content['departments'][word] = target
        key = ''
    else:
        raise DictionaryError('Nieznana kategoria słownika.')
    if override and key and key not in content['overrides']:
        content['overrides'].append(key)
    return update_draft(conn, actor, version, content)


def remove_entries(conn: sqlite3.Connection, actor: dict, version: int, keys: list[str]) -> list[str]:
    """keys: 'headers|Kind|field|word', 'statuses|Kind|word', 'test_results|word', 'departments|alias'."""
    content = json.loads(json.dumps(get_version(conn, version)['content']))
    for key in keys:
        parts = key.split('|')
        if parts[0] == 'headers' and len(parts) == 4:
            words = content['headers'].get(parts[1], {}).get(parts[2], [])
            if parts[3] in words:
                words.remove(parts[3])
        elif parts[0] == 'statuses' and len(parts) == 3:
            content['statuses'].get(parts[1], {}).pop(parts[2], None)
        elif parts[0] in ('test_results', 'departments') and len(parts) == 2:
            content[parts[0]].pop(parts[1], None)
    return update_draft(conn, actor, version, content)


def activate(conn: sqlite3.Connection, actor: dict, version: int) -> None:
    control.require_admin(actor)
    v = get_version(conn, version)
    if v['state'] != 'DRAFT':
        raise DictionaryError('Aktywować można wersję roboczą (wcześniejszą wersję przywraca się jako nową wersję roboczą).')
    _, conflicts = check(conn, v['content'])
    if conflicts:
        raise DictionaryError('Słownik ma sprzeczne wpisy — usuń je albo oznacz świadome nadpisanie: ' + ' '.join(conflicts[:3]))
    with control._tx(conn, actor):
        previous = conn.execute("SELECT version FROM dictionary_versions WHERE state = 'ACTIVE'").fetchone()
        conn.execute("UPDATE dictionary_versions SET state = 'ARCHIVED' WHERE state = 'ACTIVE'")
        conn.execute("UPDATE dictionary_versions SET state = 'ACTIVE', activated_by = ?, activated_at = ? WHERE version = ?",
                     (actor['username'], control._now(), version))
        control.audit(conn, actor, 'DICTIONARY_ACTIVATED', target=f'v{version}', old={'active': previous[0] if previous else None},
                      new={'active': version, 'entries': count(v['content']), 'restored_from': v['restored_from']})


# --- effective vocabularies used by the application -------------------------------------------------------------------

def test_words(content: dict) -> dict[str, str]:
    """normalised word -> internal FAT/SAT state (NOT_RUN, PASSED, FAILED, BLOCKED, NO_DATA)."""
    return {norm(w): TEST_TARGETS[t] for w, t in (content.get('test_results') or {}).items()}


def header_synonyms(content: dict, kind: str) -> dict[str, list[str]]:
    return {f: list(s) for f, s in ((content.get('headers') or {}).get(kind) or {}).items()}


def status_words(content: dict, kind: str) -> dict[str, str]:
    return {norm(w): t for w, t in ((content.get('statuses') or {}).get(kind) or {}).items()}


def department_aliases(content: dict) -> dict[str, str]:
    return {norm(a): d for a, d in (content.get('departments') or {}).items()}


def impact(conn_ctl: sqlite3.Connection, conn_data: sqlite3.Connection, candidate: dict, now: datetime) -> dict:
    """What activation would change. FAT/SAT: per project, how many tests change classification (counts only — the
    administrator does not see project contents, PF-002). Other categories: only new import proposals."""
    from . import connect, store
    from .workspace import TEST_STATES, test_state
    current, after = test_words(active(conn_ctl)['content']), test_words(candidate)
    moment = store.utc_stamp(now)
    projects = []
    for entry in control.registry(conn_ctl):
        state = connect.project_state(conn_data, entry, moment)['state'] or {}
        moves: dict[str, int] = {}
        for (kind, _key), f in state.items():
            if kind != 'Commissioning':
                continue
            a, b = test_state(f.get('test_result'), current), test_state(f.get('test_result'), after)
            if a != b:
                label = f'{TEST_STATES[a]} → {TEST_STATES[b]}'
                moves[label] = moves.get(label, 0) + 1
        if moves:
            projects.append({'project_id': entry['project_id'], 'changes': moves, 'total': sum(moves.values())})
    return {'fat_sat': projects, 'proposals_only': ['nagłówki', 'statusy', 'skróty działów']}
