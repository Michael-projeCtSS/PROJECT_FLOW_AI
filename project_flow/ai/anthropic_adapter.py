"""Anthropic (Claude) adapter — official `anthropic` Python SDK (verified against anthropic 2.14.0, 2026-11-29).

Messages API with structured output (`output_config.format` json_schema) and explicit effort; on the Claude 5 family
thinking is adaptive by default, so no `thinking` parameter is sent. Server-side refusal fallback is opted in
(`fallbacks="default"`, beta `server-side-fallback-2026-07-01`); a final `stop_reason == "refusal"` is an error.
The client gets the key and the fixed base URL explicitly (no environment credentials, profiles or base URL), the SDK's
own retries are disabled (the service retries uniformly), redirects are not followed and proxies/netrc from the
environment are not used. Tests inject an `httpx2.MockTransport`; no request leaves the machine during development.
"""
from __future__ import annotations

from .contract import AIConfig, AIError, AIRequest, AIResult, from_status, parse_json
from .endpoints import resolve

FALLBACK_BETA = 'server-side-fallback-2026-07-01'
EFFORT_MODELS = ('claude-opus-5', 'claude-sonnet-5', 'claude-haiku-5', 'claude-fable-5', 'claude-mythos-5', 'claude-opus-4-8',
                 'claude-opus-4-7', 'claude-opus-4-6', 'claude-sonnet-4-6')


def _client(cfg: AIConfig, secret: str, transport=None):
    try:
        import anthropic
    except ImportError as exc:  # pragma: no cover - the library is in the lock
        raise AIError('LIBRARY_MISSING', 'anthropic') from exc
    http = anthropic.DefaultHttpxClient(transport=transport, follow_redirects=False, trust_env=False)
    return anthropic, anthropic.Anthropic(api_key=secret, base_url=resolve('anthropic'), timeout=float(cfg.timeout_s), max_retries=0,
                                          http_client=http)


def _mapped(anthropic, exc) -> AIError:
    if isinstance(exc, anthropic.APITimeoutError):
        return AIError('TIMEOUT')
    if isinstance(exc, anthropic.APIConnectionError):
        return AIError('CONNECTION')
    if isinstance(exc, anthropic.APIStatusError):
        return from_status(exc.status_code, exc.response.headers, getattr(exc, 'request_id', None))
    return AIError('BAD_RESPONSE', type(exc).__name__)


def complete(cfg: AIConfig, secret: str, request: AIRequest, transport=None) -> AIResult:
    anthropic, client = _client(cfg, secret, transport)
    output_config = {'format': {'type': 'json_schema', 'schema': request.schema}}
    if cfg.model.startswith(EFFORT_MODELS):
        output_config['effort'] = 'medium'
    try:
        message = client.beta.messages.create(
            model=cfg.model, max_tokens=cfg.max_output_tokens, system=request.system,
            messages=[{'role': 'user', 'content': request.user}], output_config=output_config,
            betas=[FALLBACK_BETA], fallbacks='default')
    except anthropic.AnthropicError as exc:
        raise _mapped(anthropic, exc) from None
    rid = getattr(message, '_request_id', None)
    if message.stop_reason == 'refusal':
        raise AIError('REFUSED', str(getattr(getattr(message, 'stop_details', None), 'category', '') or ''), request_id=rid)
    if message.stop_reason == 'max_tokens':
        raise AIError('TRUNCATED', request_id=rid)
    text = ''.join(b.text for b in message.content if getattr(b, 'type', '') == 'text')
    usage = message.usage
    return AIResult(parse_json(text, rid), int(usage.input_tokens or 0), int(usage.output_tokens or 0), rid, message.model,
                    message.stop_reason or '', {'fallback': any(getattr(b, 'type', '') == 'fallback' for b in message.content)})


def check(cfg: AIConfig, secret: str, transport=None) -> dict:
    """Connection test without tokens: the key is valid and the model is visible (GET /v1/models/{id})."""
    anthropic, client = _client(cfg, secret, transport)
    try:
        info = client.models.retrieve(cfg.model)
    except anthropic.AnthropicError as exc:
        raise _mapped(anthropic, exc) from None
    return {'model': info.id, 'request_id': getattr(info, '_request_id', None),
            'max_input_tokens': getattr(info, 'max_input_tokens', None)}
