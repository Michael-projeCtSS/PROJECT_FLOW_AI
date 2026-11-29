"""Provider-neutral orchestration: configuration, honest integration state, deliberate connection test, guarded calls
(state, environment, context limit, monthly token budget, per-user rate), uniform retries and the call log.

Integration states (never "CONNECTED" unless a test verified exactly the current configuration):
LOCAL (no language model), NOT_CONFIGURED, DISABLED, READY_TO_TEST, CONNECTED, ERROR, NO_PERMISSION.
The call log (`ai_calls`) keeps usage, request ids and error codes — never prompts, answers or keys.
"""
from __future__ import annotations

import hashlib
import importlib
import json
import os
import re
import time
from datetime import datetime, timedelta, timezone

from .. import control, secret_store, store
from . import endpoints
from .contract import DEFAULT_MODEL, ERRORS, LLM_PROVIDERS, PROVIDERS, AIConfig, AIError, AIRequest, AIResult, estimate_tokens

ADAPTERS = {'anthropic': 'anthropic_adapter', 'openai': 'openai_adapter', 'ollama': 'ollama_adapter'}
STATES = {'LOCAL': 'tryb lokalny (bez modelu językowego)', 'NOT_CONFIGURED': 'nieskonfigurowana', 'DISABLED': 'wyłączona',
          'READY_TO_TEST': 'gotowa do testu', 'CONNECTED': 'połączona', 'ERROR': 'błąd', 'NO_PERMISSION': 'brak uprawnień'}
USER_CALLS_PER_HOUR = 30
RETRY_CAP_S = 10.0
KEYS = ('provider', 'model', 'mode', 'timeout_s', 'context_limit', 'monthly_budget', 'updated_at', 'updated_by', 'history_retention_days',
        'external_enabled', 'endpoint', 'max_context_tokens', 'max_output_tokens', 'max_retries', 'connection_state', 'connection_hash',
        'connection_checked_at', 'connection_detail')
MODEL_NAME = re.compile(r'[A-Za-z0-9][A-Za-z0-9._:/-]{0,79}')
SECRET_LIKE = re.compile(r'(sk-|key|secret|token|password|hasło|bearer)', re.I)

sleep = time.sleep          # replaced in tests (no real waiting)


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


def state(conn_ctl, environ=None, reader=None) -> dict:
    """The honest state of the configured AI integration (for the AI centre and the Integration Center)."""
    s = settings(conn_ctl)
    provider = s['provider']
    info = PROVIDERS.get(provider, PROVIDERS['deterministic'])
    secret = secret_store.status(info['secret'], environ, reader or secret_store._windows_read)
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
    if s['connection_hash'] != _hash(s, secret['source']) or not s['connection_state']:
        return done('READY_TO_TEST', ERRORS['NOT_VERIFIED'])
    if s['connection_state'] == 'OK':
        return done('CONNECTED', s['connection_detail'])
    code = 'NO_PERMISSION' if s['connection_state'] in ('AUTH', 'PERMISSION') else 'ERROR'
    return done(code, ERRORS.get(s['connection_state'], s['connection_state']))


def record(conn_ctl, provider: str, model: str, purpose: str, outcome: str, now: datetime, *, user: dict | None = None,
           project_id: str | None = None, code: str = '', result: AIResult | None = None, latency_ms: int = 0, attempts: int = 1,
           request_id: str | None = None) -> None:
    conn_ctl.execute('INSERT INTO ai_calls (at, provider, model, purpose, user_id, project_id, outcome, error_code, input_tokens, output_tokens, '
                     'request_id, latency_ms, attempts) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
                     (store.utc_stamp(now), provider, model[:80], purpose, (user or {}).get('id'), project_id, outcome, code[:60],
                      result.input_tokens if result else 0, result.output_tokens if result else 0,
                      ((result.request_id if result else None) or request_id or '')[:80], latency_ms, attempts))


def _month_start(now: datetime) -> str:
    from .. import reports
    local = reports.warsaw(now).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    return store.utc_stamp(local.astimezone(timezone.utc))


def usage(conn_ctl, now: datetime) -> dict:
    s = settings(conn_ctl)
    external = tuple(p for p in LLM_PROVIDERS if PROVIDERS[p]['external'])
    rows = conn_ctl.execute("SELECT provider, count(*), sum(outcome = 'OK'), sum(outcome != 'OK'), sum(input_tokens), sum(output_tokens) "
                            'FROM ai_calls WHERE at >= ? GROUP BY provider ORDER BY provider', (_month_start(now),)).fetchall()
    by = [dict(zip(('provider', 'calls', 'ok', 'failed', 'input_tokens', 'output_tokens'), (p, c, ok or 0, bad or 0, i or 0, o or 0)))
          for p, c, ok, bad, i, o in rows]
    used = sum(r['input_tokens'] + r['output_tokens'] for r in by if r['provider'] in external)
    budget = int(s['monthly_budget']) * 1000
    return {'by_provider': by, 'external_tokens': used, 'budget_tokens': budget, 'remaining': max(budget - used, 0), 'since': _month_start(now)}


def errors(conn_ctl, limit: int = 20) -> list[dict]:
    keys = ('at', 'provider', 'model', 'purpose', 'outcome', 'error_code', 'request_id', 'attempts')
    return [dict(zip(keys, r)) for r in conn_ctl.execute(f"SELECT {', '.join(keys)} FROM ai_calls WHERE outcome != 'OK' ORDER BY id DESC LIMIT ?",
                                                          (limit,))]


def _adapter(provider: str):
    return importlib.import_module(f'{__package__}.{ADAPTERS[provider]}')


def test_connection(conn_ctl, actor: dict, now: datetime, environ=None, reader=None) -> dict:
    """Deliberate administrator action: verify the key and the model without generating tokens; bound to the config."""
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
        conn_ctl.execute('UPDATE ai_settings SET connection_state = ?, connection_hash = ?, connection_checked_at = ?, connection_detail = ? '
                         'WHERE id = 1', ('OK' if outcome == 'OK' else code, _hash(s, source), store.utc_stamp(now), detail[:200]))
        record(conn_ctl, provider, cfg.model, 'CONNECTION_TEST', outcome, now, user=actor, code=code, latency_ms=latency, request_id=rid)
        control.audit(conn_ctl, actor, 'AI_CONNECTION_TEST', new={'provider': provider, 'model': cfg.model, 'outcome': outcome, 'code': code})
    return state(conn_ctl, environ, reader)


def complete(conn_ctl, request: AIRequest, *, purpose: str, user: dict, project_id: str | None, now: datetime, environ=None,
             reader=None) -> AIResult:
    """One guarded structured completion. Raises AIError (the caller falls back to the deterministic mode, labelled)."""
    environ = os.environ if environ is None else environ
    s = settings(conn_ctl)
    st = state(conn_ctl, environ, reader)
    provider, cfg = s['provider'], config(s)
    if st['code'] != 'CONNECTED':
        raise AIError({'NOT_CONFIGURED': 'NOT_CONFIGURED', 'DISABLED': 'DISABLED', 'LOCAL': 'NOT_CONFIGURED'}.get(st['code'], 'NOT_VERIFIED'))
    info = PROVIDERS[provider]

    def blocked(code, detail=''):
        record(conn_ctl, provider, cfg.model, purpose, 'BLOCKED', now, user=user, project_id=project_id, code=code)
        return AIError(code, detail)
    if endpoints.env_overrides(provider, environ):
        raise blocked('ENVIRONMENT_OVERRIDE', ', '.join(endpoints.env_overrides(provider, environ)))
    estimate = estimate_tokens(request.system) + estimate_tokens(request.user)
    if estimate > cfg.max_context_tokens:
        raise blocked('CONTEXT_TOO_LARGE', f'{estimate} > {cfg.max_context_tokens}')
    if info['external']:
        u = usage(conn_ctl, now)
        if u['budget_tokens'] == 0 or u['external_tokens'] + estimate + cfg.max_output_tokens > u['budget_tokens']:
            raise blocked('BUDGET_EXCEEDED')
    hour_ago = store.utc_stamp(now - timedelta(hours=1))
    if conn_ctl.execute("SELECT count(*) FROM ai_calls WHERE user_id = ? AND at >= ? AND purpose != 'CONNECTION_TEST' AND outcome != 'BLOCKED'",
                        (user.get('id'), hour_ago)).fetchone()[0] >= USER_CALLS_PER_HOUR:
        raise blocked('USER_RATE_LIMIT')
    secret = secret_store.get(info['secret'], environ, reader or secret_store._windows_read)[0] if info['secret'] else None
    adapter, started = _adapter(provider), time.monotonic()
    for attempt in range(1, cfg.max_retries + 2):
        try:
            result = adapter.complete(cfg, secret, request, transport_for(provider))
        except AIError as exc:
            wait = exc.retry_after if exc.retry_after is not None else float(2 ** (attempt - 1))
            if exc.retryable and attempt <= cfg.max_retries and wait <= RETRY_CAP_S:
                sleep(wait)
                continue
            record(conn_ctl, provider, cfg.model, purpose, 'ERROR', now, user=user, project_id=project_id, code=exc.code,
                   latency_ms=int((time.monotonic() - started) * 1000), attempts=attempt, request_id=exc.request_id)
            if exc.code in ('AUTH', 'PERMISSION'):  # a revoked key is visible at once in the AI centre
                conn_ctl.execute('UPDATE ai_settings SET connection_state = ?, connection_checked_at = ? WHERE id = 1',
                                 (exc.code, store.utc_stamp(now)))
            exc.detail = secret_store.redact(exc.detail, secret)
            raise
        record(conn_ctl, provider, cfg.model, purpose, 'OK', now, user=user, project_id=project_id, result=result,
               latency_ms=int((time.monotonic() - started) * 1000), attempts=attempt)
        return result
    raise AIError('PROVIDER_ERROR')  # pragma: no cover - the loop always returns or raises
