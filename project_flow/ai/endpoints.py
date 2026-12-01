"""Network endpoint policy (SSRF protection).

Cloud providers use fixed official endpoints — the administrator cannot point them anywhere else. Ollama is accepted
only on the loopback interface (IP literal; `localhost` is rewritten to 127.0.0.1 so name resolution cannot redirect
it), with an explicit port and no path, query, fragment or credentials. Redirects are never followed by the adapters.
"""
from __future__ import annotations

import ipaddress
from urllib.parse import urlsplit

from .contract import AIError

FIXED = {'anthropic': 'https://api.anthropic.com', 'openai': 'https://api.openai.com/v1'}
OLLAMA_DEFAULT = 'http://127.0.0.1:11434'
# environment variables that would silently change what the official libraries send or where (checked before use)
SDK_ENV_OVERRIDES = {
    'anthropic': ('ANTHROPIC_BASE_URL', 'ANTHROPIC_CUSTOM_HEADERS'),
    'openai': ('OPENAI_BASE_URL', 'OPENAI_ORG_ID', 'OPENAI_PROJECT_ID'),
    'ollama': ('OLLAMA_HOST', 'OLLAMA_API_KEY'),
}


def resolve(provider: str, endpoint: str = '') -> str:
    """The only URL an adapter may contact for this provider (raises ENDPOINT_REJECTED otherwise)."""
    if provider in FIXED:
        if endpoint and endpoint.rstrip('/') != FIXED[provider]:
            raise AIError('ENDPOINT_REJECTED', 'adres usług chmurowych jest stały')
        return FIXED[provider]
    if provider != 'ollama':
        raise AIError('ENDPOINT_REJECTED', 'dostawca bez połączeń sieciowych')
    raw = (endpoint or OLLAMA_DEFAULT).strip()
    try:
        parts = urlsplit(raw)
        port = parts.port
    except ValueError as exc:
        raise AIError('ENDPOINT_REJECTED', 'nieprawidłowy adres') from exc
    if parts.scheme != 'http' or parts.username or parts.password or parts.query or parts.fragment or parts.path not in ('', '/'):
        raise AIError('ENDPOINT_REJECTED', 'dozwolone tylko http://127.0.0.1:PORT bez ścieżki i danych logowania')
    host = (parts.hostname or '').lower()
    if host == 'localhost':
        host = '127.0.0.1'
    try:
        ip = ipaddress.ip_address(host)
    except ValueError as exc:
        raise AIError('ENDPOINT_REJECTED', 'serwer modeli tylko na tym komputerze (adres pętli zwrotnej)') from exc
    if not ip.is_loopback or port is None:
        raise AIError('ENDPOINT_REJECTED', 'serwer modeli tylko na tym komputerze, z jawnym portem')
    return f'http://[{ip}]:{port}' if ip.version == 6 else f'http://{ip}:{port}'


def env_overrides(provider: str, environ) -> list[str]:
    return [name for name in SDK_ENV_OVERRIDES.get(provider, ()) if environ.get(name)]
