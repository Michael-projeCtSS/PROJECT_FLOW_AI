"""Provider-neutral orchestration: configuration, honest integration state, deliberate connection test, guarded calls
with an ATOMIC budget reservation, uniform retries and the call log.

Integration states (never "CONNECTED" unless a test verified exactly the current configuration AND the current key):
LOCAL (no language model), NOT_CONFIGURED, DISABLED, READY_TO_TEST, CONNECTED, ERROR, NO_PERMISSION.

Budget (L01–L02): before a request, one BEGIN IMMEDIATE transaction recovers expired reservations, checks the user's and
the global hourly limits, the monthly token budget and the optional cost limit, and reserves the worst case
(estimated input + maximum output, for every allowed attempt). After the call the reservation is settled to the real
usage; attempts with an UNKNOWN outcome (timeout, lost connection after sending) are counted conservatively and never
released; a reservation abandoned by a crash is recovered as UNKNOWN after it expires. Windows use the billing clock
(real UTC time), never the demo/business clock. Token counts come from the provider; the cost limit is an ESTIMATE from
the tariff the administrator configured — not an invoice, and no guarantee of the provider's final bill.
The call log (`ai_calls`) keeps usage, request ids, error codes and data classes — never prompts, answers or keys.
"""
from __future__ import annotations

import hashlib
import hmac
import importlib
import json
import os
import re
import secrets
import time
from datetime import datetime, timedelta, timezone

from .. import control, secret_store, store
from . import endpoints
from .contract import DEFAULT_MODEL, ERRORS, LLM_PROVIDERS, PROVIDERS, AIConfig, AIError, AIRequest, AIResult, estimate_tokens

ADAPTERS = {'anthropic': 'anthropic_adapter', 'openai': 'openai_adapter', 'ollama': 'ollama_adapter'}
STATES = {'LOCAL': 'tryb lokalny (bez modelu językowego)', 'NOT_CONFIGURED': 'nieskonfigurowana', 'DISABLED': 'wyłączona',
          'READY_TO_TEST': 'gotowa do testu', 'CONNECTED': 'połączona', 'ERROR': 'błąd', 'NO_PERMISSION': 'brak uprawnień'}
RETRY_CAP_S = 10.0
NANO = 1_000_000_000
KEYS = ('provider', 'model', 'mode', 'timeout_s', 'context_limit', 'monthly_budget', 'updated_at', 'updated_by', 'history_retention_days',
        'external_enabled', 'endpoint', 'max_context_tokens', 'max_output_tokens', 'max_retries', 'connection_state', 'connection_hash',
        'connection_checked_at', 'connection_detail', 'user_calls_per_hour', 'global_calls_per_hour', 'price_in_nano', 'price_out_nano',
        'cost_currency', 'cost_limit_nano', 'secret_fingerprint')
MODEL_NAME = re.compile(r'[A-Za-z0-9][A-Za-z0-9._:/-]{0,79}')
SECRET_LIKE = re.compile(r'(sk-|key|secret|token|password|hasło|bearer)', re.I)
UNKNOWN_OUTCOME = frozenset({'TIMEOUT', 'CONNECTION'})  # the provider may have processed (and billed) the request

sleep = time.sleep          # replaced in tests (no real waiting)
USER_CALLS_PER_HOUR = 30    # default; configurable per installation (ai_settings.user_calls_per_hour)


def billing_clock() -> datetime:
    """Real UTC time for budgets, limits and reservation expiry — independent of the frozen demo clock."""
    return datetime.now(timezone.utc)


def transport_for(provider: str):
    """Hook for tests: a mock transport per provider. Production: None (the library's real transport)."""
    return None


def settings(conn_ctl) -> dict:
    return dict(zip(KEYS, conn_ctl.execute(f'SELECT {", ".join(KEYS)} FROM ai_settings WHERE id = 1').fetchone()))


def config(s: dict) -> AIConfig:
    return AIConfig(s['provider'], s['model'] or DEFAULT_MODEL.get(s['provider'], ''), s['endpoint'], int(s['timeout_s']),
                    int(s['max_context_tokens']), int(s['max_output_tokens']), int(s['max_retries']))


def _hash(s: dict, secret_source: str | None) -> str:
    c = config(s)
    return hashlib.sha256(json.dumps([c.provider, c.model, c.endpoint, secret_source], ensure_ascii=False).encode()).hexdigest()[:16]


def fingerprint(secret: str | None, salt: str | None = None) -> str:
    """Rotation detector: HMAC-SHA256 of the secret with a random salt, truncated. Not reversible; the secret itself is
    never stored. Empty when no secret is needed."""
    if not secret:
        return ''
    salt = salt or secrets.token_hex(8)
    return salt + ':' + hmac.new(salt.encode(), secret.encode(), hashlib.sha256).hexdigest()[:32]


def fingerprint_matches(stored: str, secret: str | None) -> bool:
    if not stored:
        return not secret
    salt = stored.split(':', 1)[0]
    return bool(secret) and hmac.compare_digest(stored, fingerprint(secret, salt))


def state(conn_ctl, environ=None, reader=None) -> dict:
    """The honest state of the configured AI integration (for the AI centre and the Integration Center)."""
    s = settings(conn_ctl)
    provider = s['provider']
    info = PROVIDERS.get(provider, PROVIDERS['deterministic'])
    reader = reader or secret_store._windows_read
    secret = secret_store.status(info['secret'], environ, reader)
    out = {'provider': provider, 'label': info['label'], 'external': info['external'], 'secret': secret,
           'checked_at': s['connection_checked_at'], 'detail': ''}

    def done(code, detail=''):
        return {**out, 'code': code, 'state': STATES[code], 'detail': detail}
    if not info['llm']:
        return done('LOCAL')
    if not config(s).model:
        return done('NOT_CONFIGURED', 'brak nazwy modelu')
    if secret['required'] and not secret['present']:
        return done('NOT_CONFIGURED', ERRORS['NO_SECRET'])
    try:
        endpoints.resolve(provider, s['endpoint'])
    except AIError as exc:
        return done('NOT_CONFIGURED', exc.message)
    if not s['external_enabled']:
        return done('DISABLED', ERRORS['DISABLED'])
    current = secret_store.get(info['secret'], environ, reader)[0] if info['secret'] else None
    if s['connection_hash'] != _hash(s, secret['source']) or not s['connection_state'] or not fingerprint_matches(s['secret_fingerprint'], current):
        return done('READY_TO_TEST', ERRORS['NOT_VERIFIED'])
    if s['connection_state'] == 'OK':
        return done('CONNECTED', s['connection_detail'])
    code = 'NO_PERMISSION' if s['connection_state'] in ('AUTH', 'PERMISSION') else 'ERROR'
    return done(code, ERRORS.get(s['connection_state'], s['connection_state']))


def record(conn_ctl, provider: str, model: str, purpose: str, outcome: str, now: datetime | None = None, *, user: dict | None = None,
           project_id: str | None = None, code: str = '', result: AIResult | None = None, latency_ms: int = 0, attempts: int = 1,
           request_id: str | None = None, data_classes: list[str] | None = None) -> None:
    """Call log row; the timestamp is the billing clock (`now` is accepted for compatibility and ignored)."""
    conn_ctl.execute('INSERT INTO ai_calls (at, provider, model, purpose, user_id, project_id, outcome, error_code, input_tokens, output_tokens, '
                     'request_id, latency_ms, attempts, data_classes) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
                     (store.utc_stamp(billing_clock()), provider, model[:80], purpose, (user or {}).get('id'), project_id, outcome, code[:60],
                      result.input_tokens if result else 0, result.output_tokens if result else 0,
                      ((result.request_id if result else None) or request_id or '')[:80], latency_ms, attempts,
                      json.dumps(sorted(data_classes or []))))


def _month_start(moment: datetime) -> str:
    from .. import reports
    local = reports.warsaw(moment).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    return store.utc_stamp(local.astimezone(timezone.utc))


def _consumed(conn_ctl, since: str) -> tuple[int, int]:
    """(tokens, cost in nano units) of external providers since `since`: settled usage, unknown outcomes (counted as
    used) and open reservations (counted at their reserved worst case)."""
    row = conn_ctl.execute("SELECT coalesce(sum(CASE WHEN state = 'RESERVED' THEN reserved_tokens ELSE used_tokens END), 0), "
                           "coalesce(sum(CASE WHEN state = 'RESERVED' THEN reserved_cost ELSE used_cost END), 0) FROM ai_reservations "
                           "WHERE external = 1 AND created_at >= ? AND state != 'RELEASED'", (since,)).fetchone()
    return int(row[0]), int(row[1])


def usage(conn_ctl, now: datetime | None = None) -> dict:
    """Usage of the current billing month (Europe/Warsaw month boundaries of the billing clock)."""
    s = settings(conn_ctl)
    since = _month_start(billing_clock())
    rows = conn_ctl.execute("SELECT provider, count(*), sum(outcome = 'OK'), sum(outcome != 'OK'), sum(input_tokens), sum(output_tokens) "
                            'FROM ai_calls WHERE at >= ? GROUP BY provider ORDER BY provider', (since,)).fetchall()
    by = [dict(zip(('provider', 'calls', 'ok', 'failed', 'input_tokens', 'output_tokens'), (p, c, ok or 0, bad or 0, i or 0, o or 0)))
          for p, c, ok, bad, i, o in rows]
    tokens, cost = _consumed(conn_ctl, since)
    budget = int(s['monthly_budget']) * 1000
    return {'by_provider': by, 'external_tokens': tokens, 'budget_tokens': budget, 'remaining': max(budget - tokens, 0), 'since': since,
            'cost': cost / NANO, 'cost_limit': s['cost_limit_nano'] / NANO, 'currency': s['cost_currency'],
            'tariff': bool(s['price_in_nano'] or s['price_out_nano']),
            'open_reservations': conn_ctl.execute("SELECT count(*) FROM ai_reservations WHERE state = 'RESERVED'").fetchone()[0]}


def errors(conn_ctl, limit: int = 20) -> list[dict]:
    keys = ('at', 'provider', 'model', 'purpose', 'outcome', 'error_code', 'request_id', 'attempts')
    return [dict(zip(keys, r)) for r in conn_ctl.execute(f"SELECT {', '.join(keys)} FROM ai_calls WHERE outcome != 'OK' ORDER BY id DESC LIMIT ?",
                                                          (limit,))]


def _adapter(provider: str):
    return importlib.import_module(f'{__package__}.{ADAPTERS[provider]}')


def test_connection(conn_ctl, actor: dict, now: datetime, environ=None, reader=None) -> dict:
    """Deliberate administrator action: verify the key and the model without generating tokens; bound to the config
    and to a fingerprint of the key in use (a rotated key needs a new test)."""
    control.require_admin(actor)
    environ = os.environ if environ is None else environ
    s = settings(conn_ctl)
    provider = s['provider']
    if provider not in LLM_PROVIDERS:
        raise AIError('NOT_CONFIGURED', 'wybierz dostawcę modelu językowego')
    info = PROVIDERS[provider]
    secret, source = secret_store.get(info['secret'], environ, reader or secret_store._windows_read) if info['secret'] else (None, None)
    cfg = config(s)
    started = time.monotonic()
    try:
        if info['secret'] and secret is None:
            raise AIError('NO_SECRET')
        if not cfg.model:
            raise AIError('NOT_CONFIGURED', 'brak nazwy modelu')
        endpoints.resolve(provider, cfg.endpoint)
        if endpoints.env_overrides(provider, environ):
            raise AIError('ENVIRONMENT_OVERRIDE', ', '.join(endpoints.env_overrides(provider, environ)))
        result = _adapter(provider).check(cfg, secret, transport_for(provider))
        outcome, code, detail, rid = 'OK', '', f"model {result['model']} dostępny", result.get('request_id')
    except AIError as exc:
        outcome, code, detail, rid = 'ERROR', exc.code, secret_store.redact(exc.message, secret), exc.request_id
    latency = int((time.monotonic() - started) * 1000)
    with control._tx(conn_ctl, actor):
        conn_ctl.execute('UPDATE ai_settings SET connection_state = ?, connection_hash = ?, connection_checked_at = ?, connection_detail = ?, '
                         'secret_fingerprint = ? WHERE id = 1', ('OK' if outcome == 'OK' else code, _hash(s, source), store.utc_stamp(now),
                                                                  detail[:200], fingerprint(secret)))
        record(conn_ctl, provider, cfg.model, 'CONNECTION_TEST', outcome, user=actor, code=code, latency_ms=latency, request_id=rid)
        control.audit(conn_ctl, actor, 'AI_CONNECTION_TEST', new={'provider': provider, 'model': cfg.model, 'outcome': outcome, 'code': code})
    return state(conn_ctl, environ, reader)


def recover_reservations(conn_ctl) -> int:
    """Reservations left RESERVED by a crash: after expiry they become UNKNOWN and stay counted (conservative)."""
    stamp = store.utc_stamp(billing_clock())
    return conn_ctl.execute("UPDATE ai_reservations SET state = 'UNKNOWN', used_tokens = reserved_tokens, used_cost = reserved_cost, "
                            "settled_at = ? WHERE state = 'RESERVED' AND expires_at < ?", (stamp, stamp)).rowcount


def _price(s: dict, tokens_in: int, tokens_out: int) -> int:
    return tokens_in * int(s['price_in_nano']) + tokens_out * int(s['price_out_nano'])


def reserve(conn_ctl, request: AIRequest, *, purpose: str, user: dict, project_id: str | None) -> int:
    """Atomically check limits and budget and reserve the worst case. Raises AIError (recorded as BLOCKED)."""
    s = settings(conn_ctl)
    cfg, provider = config(s), s['provider']
    external = PROVIDERS[provider]['external']
    attempts = cfg.max_retries + 1
    estimate = estimate_tokens(request.system) + estimate_tokens(request.user)
    need_tokens = (estimate + cfg.max_output_tokens) * attempts
    need_cost = _price(s, estimate, cfg.max_output_tokens) * attempts
    now = billing_clock()
    hour_ago = store.utc_stamp(now - timedelta(hours=1))
    code = ''
    with control._tx(conn_ctl):
        recover_reservations(conn_ctl)
        if conn_ctl.execute('SELECT count(*) FROM ai_reservations WHERE user_id = ? AND created_at >= ?', (user.get('id'), hour_ago)).fetchone()[0] \
                >= int(s['user_calls_per_hour']):
            code = 'USER_RATE_LIMIT'
        elif conn_ctl.execute('SELECT count(*) FROM ai_reservations WHERE created_at >= ?', (hour_ago,)).fetchone()[0] \
                >= int(s['global_calls_per_hour']):
            code = 'GLOBAL_RATE_LIMIT'
        elif external:
            tokens, cost = _consumed(conn_ctl, _month_start(now))
            budget = int(s['monthly_budget']) * 1000
            if budget == 0 or tokens + need_tokens > budget:
                code = 'BUDGET_EXCEEDED'
            elif s['cost_limit_nano'] and not (s['price_in_nano'] or s['price_out_nano']):
                code = 'TARIFF_MISSING'
            elif s['cost_limit_nano'] and cost + need_cost > s['cost_limit_nano']:
                code = 'COST_LIMIT_EXCEEDED'
        if code:
            record(conn_ctl, provider, cfg.model, purpose, 'BLOCKED', user=user, project_id=project_id, code=code)
        else:
            expires = now + timedelta(seconds=cfg.timeout_s * attempts + RETRY_CAP_S * cfg.max_retries + 60)
            rid = conn_ctl.execute('INSERT INTO ai_reservations (created_at, expires_at, provider, model, user_id, project_id, purpose, external, '
                                   "reserved_tokens, reserved_cost, state) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'RESERVED')",
                                   (store.utc_stamp(now), store.utc_stamp(expires), provider, cfg.model, user.get('id'), project_id, purpose,
                                    int(external), need_tokens, need_cost)).lastrowid
    if code:
        raise AIError(code)
    return rid


def _settle(conn_ctl, rid: int, state_: str, tokens: int, cost: int, attempts: int) -> None:
    with control._tx(conn_ctl):
        conn_ctl.execute("UPDATE ai_reservations SET state = ?, used_tokens = ?, used_cost = ?, attempts = ?, settled_at = ? "
                         "WHERE id = ? AND state = 'RESERVED'", (state_, tokens, cost, attempts, store.utc_stamp(billing_clock()), rid))


def complete(conn_ctl, request: AIRequest, *, purpose: str, user: dict, project_id: str | None, now: datetime, environ=None,
             reader=None, data_classes: list[str] | None = None) -> AIResult:
    """One guarded structured completion. Raises AIError (the caller falls back to the deterministic mode, labelled)."""
    environ = os.environ if environ is None else environ
    s = settings(conn_ctl)
    st = state(conn_ctl, environ, reader)
    provider, cfg = s['provider'], config(s)
    if st['code'] != 'CONNECTED':
        raise AIError({'NOT_CONFIGURED': 'NOT_CONFIGURED', 'DISABLED': 'DISABLED', 'LOCAL': 'NOT_CONFIGURED'}.get(st['code'], 'NOT_VERIFIED'))
    info = PROVIDERS[provider]
    if endpoints.env_overrides(provider, environ):
        record(conn_ctl, provider, cfg.model, purpose, 'BLOCKED', user=user, project_id=project_id, code='ENVIRONMENT_OVERRIDE')
        raise AIError('ENVIRONMENT_OVERRIDE', ', '.join(endpoints.env_overrides(provider, environ)))
    estimate = estimate_tokens(request.system) + estimate_tokens(request.user)
    if estimate > cfg.max_context_tokens:
        record(conn_ctl, provider, cfg.model, purpose, 'BLOCKED', user=user, project_id=project_id, code='CONTEXT_TOO_LARGE')
        raise AIError('CONTEXT_TOO_LARGE', f'{estimate} > {cfg.max_context_tokens}')
    rid = reserve(conn_ctl, request, purpose=purpose, user=user, project_id=project_id)
    secret = secret_store.get(info['secret'], environ, reader or secret_store._windows_read)[0] if info['secret'] else None
    adapter, started = _adapter(provider), time.monotonic()
    unknown_tokens = unknown_cost = 0
    for attempt in range(1, cfg.max_retries + 2):
        try:
            result = adapter.complete(cfg, secret, request, transport_for(provider))
        except AIError as exc:
            if exc.code in UNKNOWN_OUTCOME:
                unknown_tokens += estimate + cfg.max_output_tokens
                unknown_cost += _price(s, estimate, cfg.max_output_tokens)
            wait = exc.retry_after if exc.retry_after is not None else float(2 ** (attempt - 1))
            if exc.retryable and attempt <= cfg.max_retries and wait <= RETRY_CAP_S:
                sleep(wait)
                continue
            _settle(conn_ctl, rid, 'UNKNOWN' if unknown_tokens else 'RELEASED', unknown_tokens, unknown_cost, attempt)
            record(conn_ctl, provider, cfg.model, purpose, 'ERROR', user=user, project_id=project_id, code=exc.code,
                   latency_ms=int((time.monotonic() - started) * 1000), attempts=attempt, request_id=exc.request_id, data_classes=data_classes)
            if exc.code in ('AUTH', 'PERMISSION'):  # a revoked key is visible at once in the AI centre
                conn_ctl.execute('UPDATE ai_settings SET connection_state = ?, connection_checked_at = ? WHERE id = 1',
                                 (exc.code, store.utc_stamp(now)))
            exc.detail = secret_store.redact(exc.detail, secret)
            raise
        used = result.input_tokens + result.output_tokens + unknown_tokens
        _settle(conn_ctl, rid, 'SETTLED', used, _price(s, result.input_tokens, result.output_tokens) + unknown_cost, attempt)
        record(conn_ctl, provider, cfg.model, purpose, 'OK', user=user, project_id=project_id, result=result,
               latency_ms=int((time.monotonic() - started) * 1000), attempts=attempt, data_classes=data_classes)
        return result
    raise AIError('PROVIDER_ERROR')  # pragma: no cover - the loop always returns or raises
