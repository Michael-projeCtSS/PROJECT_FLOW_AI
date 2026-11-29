"""Common provider contract: configuration, request, result, structured errors, token estimate.

Every adapter (`anthropic_adapter`, `openai_adapter`, `ollama_adapter`) implements
    complete(cfg, secret, request, transport=None) -> AIResult      one structured (JSON schema) completion
    check(cfg, secret, transport=None) -> dict                       a no-token connection test (model lookup)
and maps every library/transport failure to `AIError` with a stable code. Retries, budgets, usage records and
fallback live in `service.py`, the same for all providers.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

# provider name -> label, whether it leaves this computer, name of the secret it needs (None = no secret)
PROVIDERS = {
    'deterministic': {'label': 'Lokalny asystent regułowy (bez modelu językowego)', 'external': False, 'secret': None, 'llm': False},
    'mock': {'label': 'MOCK — dostawca testowy (nie jest modelem LLM)', 'external': False, 'secret': None, 'llm': False},
    'anthropic': {'label': 'Anthropic (Claude) — oficjalne API', 'external': True, 'secret': 'anthropic', 'llm': True},
    'openai': {'label': 'OpenAI — oficjalne API (Responses)', 'external': True, 'secret': 'openai', 'llm': True},
    'ollama': {'label': 'Ollama — lokalny serwer modeli (127.0.0.1)', 'external': False, 'secret': None, 'llm': True},
}
LLM_PROVIDERS = tuple(p for p, i in PROVIDERS.items() if i['llm'])
DEFAULT_MODEL = {'anthropic': 'claude-opus-5-5'}  # OpenAI/Ollama models are chosen explicitly by the administrator

# structured error codes (stable, used in the UI, audit and tests)
ERRORS = {
    'NOT_CONFIGURED': 'Dostawca nie jest skonfigurowany (model, klucz lub adres).',
    'DISABLED': 'Zewnętrzni dostawcy AI są wyłączeni.',
    'NOT_VERIFIED': 'Połączenie z dostawcą nie zostało zweryfikowane dla bieżącej konfiguracji.',
    'NO_SECRET': 'Brak klucza API w magazynie poświadczeń systemu lub w zmiennej środowiskowej.',
    'ENDPOINT_REJECTED': 'Adres usługi odrzucony przez politykę sieciową (ochrona SSRF).',
    'ENVIRONMENT_OVERRIDE': 'Zmienna środowiskowa zmienia zachowanie biblioteki dostawcy — usuń ją przed użyciem.',
    'AUTH': 'Klucz API odrzucony przez dostawcę.',
    'PERMISSION': 'Brak uprawnień do modelu lub usługi.',
    'MODEL_NOT_FOUND': 'Model nie istnieje lub nie jest dostępny dla tego klucza.',
    'RATE_LIMIT': 'Przekroczony limit zapytań dostawcy.',
    'TIMEOUT': 'Przekroczony limit czasu odpowiedzi.',
    'CONNECTION': 'Brak połączenia z usługą dostawcy.',
    'PROVIDER_ERROR': 'Błąd po stronie dostawcy.',
    'BAD_REQUEST': 'Dostawca odrzucił zapytanie.',
    'BAD_RESPONSE': 'Odpowiedź dostawcy ma nieprawidłowy format.',
    'REFUSED': 'Model odmówił odpowiedzi.',
    'TRUNCATED': 'Odpowiedź przerwana limitem długości.',
    'CONTEXT_TOO_LARGE': 'Kontekst przekracza skonfigurowany limit tokenów.',
    'BUDGET_EXCEEDED': 'Wyczerpany miesięczny budżet tokenów.',
    'USER_RATE_LIMIT': 'Przekroczony limit zapytań użytkownika do modelu (na godzinę).',
    'GLOBAL_RATE_LIMIT': 'Przekroczony globalny limit zapytań do modeli (na godzinę).',
    'TARIFF_MISSING': 'Ustawiono limit kosztów, ale nie skonfigurowano taryfy modelu.',
    'COST_LIMIT_EXCEEDED': 'Przekroczony miesięczny limit kosztów (szacunek według skonfigurowanej taryfy).',
    'DATA_POLICY': 'Polityka danych projektu nie pozwala przekazać tych danych do modelu.',
    'LIBRARY_MISSING': 'Brak oficjalnej biblioteki dostawcy w środowisku.',
}
RETRYABLE = frozenset({'RATE_LIMIT', 'TIMEOUT', 'CONNECTION', 'PROVIDER_ERROR'})


class AIError(Exception):
    """A provider failure with a stable code. `detail` never contains secrets or response bodies."""

    def __init__(self, code: str, detail: str = '', *, retry_after: float | None = None, request_id: str | None = None):
        assert code in ERRORS, code
        super().__init__(code)
        self.code, self.detail, self.retry_after, self.request_id = code, detail[:160], retry_after, request_id

    @property
    def retryable(self) -> bool:
        return self.code in RETRYABLE

    @property
    def message(self) -> str:
        return ERRORS[self.code] + (f' ({self.detail})' if self.detail else '')


@dataclass(frozen=True)
class AIConfig:
    provider: str
    model: str
    endpoint: str = ''              # only Ollama (loopback); cloud endpoints are fixed constants
    timeout_s: int = 20
    max_context_tokens: int = 8000  # estimated input budget per request
    max_output_tokens: int = 1200
    max_retries: int = 1


@dataclass(frozen=True)
class AIRequest:
    system: str
    user: str
    schema: dict
    schema_name: str = 'answer'


@dataclass
class AIResult:
    data: dict
    input_tokens: int
    output_tokens: int
    request_id: str | None
    model: str
    stop_reason: str = ''
    meta: dict = field(default_factory=dict)


def from_status(status: int, headers=None, request_id: str | None = None) -> AIError:
    """HTTP status of a provider response -> structured error (shared by all adapters)."""
    retry_after = None
    try:
        retry_after = float((headers or {}).get('retry-after')) if (headers or {}).get('retry-after') else None
    except (TypeError, ValueError):
        retry_after = None
    code = {400: 'BAD_REQUEST', 401: 'AUTH', 403: 'PERMISSION', 404: 'MODEL_NOT_FOUND', 408: 'TIMEOUT', 413: 'CONTEXT_TOO_LARGE',
            422: 'BAD_REQUEST', 429: 'RATE_LIMIT'}.get(status, 'PROVIDER_ERROR' if status >= 500 else 'BAD_REQUEST')
    return AIError(code, f'HTTP {status}', retry_after=retry_after, request_id=request_id)


def parse_json(text: str, request_id: str | None) -> dict:
    import json
    try:
        data = json.loads(text)
    except (TypeError, ValueError) as exc:
        raise AIError('BAD_RESPONSE', 'odpowiedź nie jest JSON', request_id=request_id) from exc
    if not isinstance(data, dict):
        raise AIError('BAD_RESPONSE', 'oczekiwano obiektu JSON', request_id=request_id)
    return data


def estimate_tokens(text: str) -> int:
    """Conservative, deterministic estimate (≈3 characters per token for Polish/English text with JSON)."""
    return math.ceil(len(text) / 3)
