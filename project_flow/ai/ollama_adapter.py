"""Ollama adapter — official `ollama` Python library (verified against ollama 0.6.3 and the /api/chat reference,
2026-11-29): POST /api/chat with `format` = JSON schema, `options.num_ctx` / `options.num_predict`, `stream=False`;
token usage from `prompt_eval_count` / `eval_count`. Only a loopback endpoint is allowed (`endpoints.resolve`), no
redirects, no proxies from the environment. The connection test lists local models (GET /api/tags) — no generation.
Tests inject an `httpx.MockTransport`.
"""
from __future__ import annotations

from .contract import AIConfig, AIError, AIRequest, AIResult, from_status, parse_json
from .endpoints import resolve


def _client(cfg: AIConfig, transport=None):
    try:
        import httpx
        import ollama
    except ImportError as exc:  # pragma: no cover - the library is in the lock
        raise AIError('LIBRARY_MISSING', 'ollama') from exc
    kwargs = {'transport': transport} if transport is not None else {}
    client = ollama.Client(host=resolve('ollama', cfg.endpoint), timeout=float(cfg.timeout_s), follow_redirects=False, trust_env=False,
                           **kwargs)
    return ollama, httpx, client


def _mapped(ollama, httpx, exc) -> AIError:
    if isinstance(exc, ollama.ResponseError):
        return from_status(int(getattr(exc, 'status_code', 500) or 500))
    if isinstance(exc, httpx.TimeoutException):
        return AIError('TIMEOUT')
    if isinstance(exc, (httpx.TransportError, ConnectionError)):
        return AIError('CONNECTION')
    return AIError('BAD_RESPONSE', type(exc).__name__)


def complete(cfg: AIConfig, secret: str | None, request: AIRequest, transport=None) -> AIResult:
    ollama, httpx, client = _client(cfg, transport)
    try:
        response = client.chat(model=cfg.model, stream=False, format=request.schema,
                               messages=[{'role': 'system', 'content': request.system}, {'role': 'user', 'content': request.user}],
                               options={'num_ctx': cfg.max_context_tokens + cfg.max_output_tokens, 'num_predict': cfg.max_output_tokens})
    except Exception as exc:  # noqa: BLE001 - every library/transport failure becomes a structured error
        raise _mapped(ollama, httpx, exc) from None
    if response.done_reason == 'length':
        raise AIError('TRUNCATED')
    return AIResult(parse_json(response.message.content or '', None), int(response.prompt_eval_count or 0), int(response.eval_count or 0),
                    None, response.model or cfg.model, response.done_reason or '')


def check(cfg: AIConfig, secret: str | None, transport=None) -> dict:
    ollama, httpx, client = _client(cfg, transport)
    try:
        listed = client.list()
    except Exception as exc:  # noqa: BLE001
        raise _mapped(ollama, httpx, exc) from None
    names = {m.model for m in listed.models}
    if cfg.model not in names and f'{cfg.model}:latest' not in names:
        raise AIError('MODEL_NOT_FOUND', 'model nie jest pobrany na lokalnym serwerze')
    return {'model': cfg.model, 'request_id': None}
