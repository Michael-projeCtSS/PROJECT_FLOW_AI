"""OpenAI adapter — official `openai` Python SDK (verified against openai 3.60.0 and the Structured Outputs guide,
2026-11-29): Responses API with `text.format` json_schema (strict), `store=False`, `max_output_tokens`; an incomplete
response (`status == "incomplete"`) and a `refusal` content part are errors. Explicit key and fixed base URL (no
environment credentials, organisation or base URL), SDK retries off (the service retries), no redirects, no proxies
from the environment. Tests inject an `httpx2.MockTransport`.
"""
from __future__ import annotations

from .contract import AIConfig, AIError, AIRequest, AIResult, from_status, parse_json
from .endpoints import resolve


def _client(cfg: AIConfig, secret: str, transport=None):
    try:
        import openai
    except ImportError as exc:  # pragma: no cover - the library is in the lock
        raise AIError('LIBRARY_MISSING', 'openai') from exc
    http = openai.DefaultHttpxClient(transport=transport, follow_redirects=False, trust_env=False)
    return openai, openai.OpenAI(api_key=secret, base_url=resolve('openai'), timeout=float(cfg.timeout_s), max_retries=0, http_client=http)


def _mapped(openai, exc) -> AIError:
    if isinstance(exc, openai.APITimeoutError):
        return AIError('TIMEOUT')
    if isinstance(exc, openai.APIConnectionError):
        return AIError('CONNECTION')
    if isinstance(exc, openai.APIStatusError):
        return from_status(exc.status_code, exc.response.headers, getattr(exc, 'request_id', None))
    return AIError('BAD_RESPONSE', type(exc).__name__)


def complete(cfg: AIConfig, secret: str, request: AIRequest, transport=None) -> AIResult:
    openai, client = _client(cfg, secret, transport)
    try:
        response = client.responses.create(
            model=cfg.model, instructions=request.system, input=request.user, max_output_tokens=cfg.max_output_tokens, store=False,
            text={'format': {'type': 'json_schema', 'name': request.schema_name, 'schema': request.schema, 'strict': True}})
    except openai.OpenAIError as exc:
        raise _mapped(openai, exc) from None
    rid = getattr(response, '_request_id', None)
    if response.status == 'incomplete':
        reason = getattr(response.incomplete_details, 'reason', '') or ''
        raise AIError('TRUNCATED' if reason == 'max_output_tokens' else 'REFUSED', reason, request_id=rid)
    for item in response.output or []:
        for part in getattr(item, 'content', None) or []:
            if getattr(part, 'type', '') == 'refusal':
                raise AIError('REFUSED', request_id=rid)
    usage = response.usage
    return AIResult(parse_json(response.output_text, rid), int(getattr(usage, 'input_tokens', 0) or 0),
                    int(getattr(usage, 'output_tokens', 0) or 0), rid, response.model or cfg.model, response.status or '')


def check(cfg: AIConfig, secret: str, transport=None) -> dict:
    """Connection test without tokens: GET /v1/models/{id}."""
    openai, client = _client(cfg, secret, transport)
    try:
        info = client.models.retrieve(cfg.model)
    except openai.OpenAIError as exc:
        raise _mapped(openai, exc) from None
    return {'model': info.id, 'request_id': getattr(info, '_request_id', None)}
