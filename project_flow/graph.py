"""Microsoft Graph foundation (Sprint 08 / ETAP D): read-only access to SharePoint workbooks.

Authentication: OAuth 2.0 client credentials of an app registration created by the IT administrator
(`POST https://login.microsoftonline.com/{tenant}/oauth2/v2.0/token`, scope `https://graph.microsoft.com/.default`).
Recommended application permission: **Sites.Selected** (read) with an explicit grant per site — no tenant-wide
`Sites.Read.All`, no write permission. The client secret comes only from `secret_store` (environment variable
`PROJECT_FLOW_AI_GRAPH_CLIENT_SECRET` or Windows Credential Manager `ProjectFlowAI/graph`); the access token lives in
memory for one operation and is never stored or logged.

Download integrity: item metadata (size, eTag, QuickXorHash) is read before the download; the content must have
exactly that size and hash, and the eTag must be the same after the download (otherwise the file changed meanwhile).
The `/content` redirect is followed manually and only to an HTTPS host under `.sharepoint.com`, WITHOUT the bearer
token (the pre-authenticated download URL needs none). Fixed endpoints, validated identifiers, no other hosts.
Tests use `httpx.MockTransport` with recorded Graph response shapes; no company tenant is contacted in development.
"""
from __future__ import annotations

import base64
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from time import monotonic
from urllib.parse import quote, urlsplit

import httpx

from .retry import retry_after_seconds

GRAPH = 'https://graph.microsoft.com/v1.0'
LOGIN = 'https://login.microsoftonline.com'
SCOPE = 'https://graph.microsoft.com/.default'
DOWNLOAD_HOST_SUFFIXES = ('.sharepoint.com',)
GUID = re.compile(r'[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}')
DRIVE_ID = re.compile(r'b![A-Za-z0-9_-]{20,200}')
ITEM_ID = re.compile(r'[A-Za-z0-9]{10,80}')


class GraphError(Exception):
    """Structured Graph failure; `code` is a source error code (see source_io.CODES). No tokens or bodies inside."""

    def __init__(self, code: str, detail: str = '', retry_after: float | None = None, retry_after_header: str = ''):
        super().__init__(code)
        self.code, self.detail, self.retry_after, self.level = code, detail[:160], retry_after, ''
        self.retry_after_header = retry_after_header  # raw Retry-After, re-evaluated against the caller's real clock


def transport_for():
    """Hook for tests (mock Graph). Production: None — the real HTTPS transport."""
    return None


def quickxorhash(data: bytes) -> str:
    """Microsoft QuickXorHash (OneDrive for Business / SharePoint `file.hashes.quickXorHash`): every byte is XORed into a
    160-bit circular vector at bit (index * 11) mod 160, then the length (64-bit little-endian) is XORed into the last
    8 bytes; result base64 of the 20-byte little-endian vector. Bytes 160 apart share a position, so blocks are folded
    first (fast for multi-megabyte files)."""
    folded = 0
    for start in range(0, len(data), 160):
        folded ^= int.from_bytes(data[start:start + 160], 'little')
    column = folded.to_bytes(160, 'little')
    vector, mask = 0, (1 << 160) - 1
    for i, byte in enumerate(column):
        if byte:
            shifted = byte << ((i * 11) % 160)
            vector ^= (shifted & mask) | (shifted >> 160)
    vector ^= (len(data) & ((1 << 64) - 1)) << 96
    return base64.b64encode(vector.to_bytes(20, 'little')).decode('ascii')


@dataclass(frozen=True)
class GraphConfig:
    tenant_id: str
    client_id: str
    timeout_s: float = 30.0


def validate_ids(tenant_id: str, client_id: str) -> None:
    if not GUID.fullmatch(tenant_id or '') or not GUID.fullmatch(client_id or ''):
        raise GraphError('CONFIG_INVALID', 'identyfikator dzierżawy i aplikacji muszą być identyfikatorami GUID')


def validate_location(location: dict) -> dict:
    """SharePoint item address: drive id + item id, or drive id + path of an .xlsx inside the drive."""
    drive = str(location.get('drive_id', '')).strip()
    item = str(location.get('item_id', '')).strip()
    path = str(location.get('item_path', '')).strip().replace('\\', '/').strip('/')
    if not DRIVE_ID.fullmatch(drive):
        raise GraphError('CONFIG_INVALID', 'identyfikator biblioteki (drive id) SharePoint ma postać b!…')
    if item:
        if not ITEM_ID.fullmatch(item):
            raise GraphError('CONFIG_INVALID', 'nieprawidłowy identyfikator elementu')
        return {'drive_id': drive, 'item_id': item}
    parts = path.split('/')
    if (not path or len(path) > 400 or not path.lower().endswith('.xlsx') or any(p in ('', '.', '..') or p.startswith('~$') for p in parts)
            or re.search(r'[\x00-\x1f:*?"<>|#%]', path)):
        raise GraphError('CONFIG_INVALID', 'ścieżka pliku .xlsx w bibliotece, bez „..”, znaków specjalnych i plików blokady')
    return {'drive_id': drive, 'item_path': path}


class GraphClient:
    def __init__(self, config: GraphConfig, secret: str, transport=None):
        validate_ids(config.tenant_id, config.client_id)
        self.config, self._secret, self._token = config, secret, None
        self._http = httpx.Client(transport=transport if transport is not None else transport_for(), timeout=config.timeout_s,
                                  follow_redirects=False, trust_env=False)

    def close(self) -> None:
        self._http.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def _send(self, method: str, url: str, **kwargs) -> httpx.Response:
        try:
            return self._http.request(method, url, **kwargs)
        except httpx.TimeoutException as exc:
            raise GraphError('NETWORK_UNAVAILABLE', 'przekroczony czas odpowiedzi') from exc
        except httpx.TransportError as exc:
            raise GraphError('NETWORK_UNAVAILABLE', 'brak połączenia z Microsoft Graph') from exc

    @staticmethod
    def _failed(response: httpx.Response) -> GraphError:
        status = response.status_code
        header = response.headers.get('retry-after') or ''
        retry_after = retry_after_seconds(header, datetime.now(timezone.utc))  # seconds or HTTP-date
        if status in (429, 503):
            return GraphError('SOURCE_THROTTLED', f'HTTP {status}', retry_after, header)
        code = {400: 'GRAPH_ERROR', 401: 'ACCESS_DENIED', 403: 'ACCESS_DENIED', 404: 'SOURCE_UNAVAILABLE', 410: 'SOURCE_UNAVAILABLE'}.get(
            status, 'GRAPH_ERROR')
        return GraphError(code, f'HTTP {status}')

    def token(self) -> str:
        if self._token is None:
            response = self._send('POST', f'{LOGIN}/{self.config.tenant_id}/oauth2/v2.0/token', data={
                'grant_type': 'client_credentials', 'client_id': self.config.client_id, 'client_secret': self._secret, 'scope': SCOPE})
            if response.status_code != 200:
                raise GraphError('ACCESS_DENIED', f'token: HTTP {response.status_code}')
            try:
                self._token = str(response.json()['access_token'])
            except (ValueError, KeyError, TypeError) as exc:
                raise GraphError('GRAPH_ERROR', 'nieprawidłowa odpowiedź usługi tokenów') from exc
        return self._token

    def get_json(self, path: str) -> dict:
        response = self._send('GET', GRAPH + path, headers={'Authorization': f'Bearer {self.token()}'})
        if response.status_code != 200:
            raise self._failed(response)
        try:
            return response.json()
        except ValueError as exc:
            raise GraphError('GRAPH_ERROR', 'odpowiedź nie jest JSON') from exc

    def get_url(self, url: str, prefer: str = '') -> dict:
        """GET an absolute Graph URL (nextLink / deltaLink). Only graph.microsoft.com/v1.0 is allowed (SSRF)."""
        if not url.startswith(GRAPH + '/') or re.search(r'[\s\\]', url.split('?', 1)[0]):  # the host is fixed by the prefix
            raise GraphError('DOWNLOAD_REJECTED', 'adres spoza Microsoft Graph')
        headers = {'Authorization': f'Bearer {self.token()}'}
        if prefer:
            headers['Prefer'] = prefer
        response = self._send('GET', url, headers=headers)
        if response.status_code != 200:
            raise self._failed(response)
        try:
            return response.json()
        except ValueError as exc:
            raise GraphError('GRAPH_ERROR', 'odpowiedź nie jest JSON') from exc

    @staticmethod
    def item_path(location: dict) -> str:
        loc = validate_location(location)
        if 'item_id' in loc:
            return f"/drives/{loc['drive_id']}/items/{loc['item_id']}"
        return f"/drives/{loc['drive_id']}/root:/{quote(loc['item_path'])}:"

    def download(self, location: dict, max_size: int, time_limit_s: float | None = None) -> bytes:
        """L05: streamed download. At most one redirect (Graph /content -> pre-authenticated SharePoint URL, without the
        bearer token), Content-Length checked when present, a hard limit on bytes actually received (the transfer is
        cut off as soon as it is exceeded) and an overall time limit."""
        deadline = monotonic() + (time_limit_s or self.config.timeout_s * 4)
        url, headers = GRAPH + self.item_path(location) + '/content', {'Authorization': f'Bearer {self.token()}'}
        for hop in range(2):
            try:
                with self._http.stream('GET', url, headers=headers) as response:
                    if monotonic() > deadline:
                        raise GraphError('NETWORK_UNAVAILABLE', 'przekroczony czas pobierania')
                    if response.status_code in (301, 302, 303, 307, 308):
                        target = response.headers.get('location', '')
                        parts = urlsplit(target)
                        host = (parts.hostname or '').lower()
                        if hop or parts.scheme != 'https' or parts.username or not host.endswith(DOWNLOAD_HOST_SUFFIXES):
                            raise GraphError('DOWNLOAD_REJECTED', 'przekierowanie poza dozwolony host SharePoint lub kolejne przekierowanie')
                        url, headers = target, {}  # pre-authenticated URL: the bearer token is NOT sent to it
                        continue
                    if response.status_code != 200:
                        response.read()
                        raise self._failed(response)
                    declared = response.headers.get('content-length')
                    if declared and declared.isdigit() and int(declared) > max_size:
                        raise GraphError('SOURCE_TOO_LARGE', f'Content-Length {declared} B')
                    chunks, total = [], 0
                    for chunk in response.iter_bytes():
                        total += len(chunk)
                        if total > max_size:
                            raise GraphError('SOURCE_TOO_LARGE', f'przerwano po {total} B')
                        if monotonic() > deadline:
                            raise GraphError('NETWORK_UNAVAILABLE', 'przekroczony czas pobierania')
                        chunks.append(chunk)
                    return b''.join(chunks)
            except httpx.TimeoutException as exc:
                raise GraphError('NETWORK_UNAVAILABLE', 'przekroczony czas odpowiedzi') from exc
            except httpx.TransportError as exc:
                raise GraphError('NETWORK_UNAVAILABLE', 'przerwane połączenie podczas pobierania') from exc
        raise GraphError('DOWNLOAD_REJECTED', 'zbyt wiele przekierowań')  # pragma: no cover

    def verify(self, location: dict) -> list[str]:
        """L06: verify access level by level — site, document library, the item itself (GET only). Returns the levels
        verified; raises GraphError with `level` set on the first level that fails."""
        loc = validate_location(location)
        verified = []
        try:
            drive = self.get_json(f"/drives/{loc['drive_id']}?$select=id,name,sharePointIds")
        except GraphError as exc:  # the library lookup also tells which site it belongs to
            exc.level = 'LIBRARY'
            raise
        site_id = str((drive.get('sharePointIds') or {}).get('siteId') or '')
        if not re.fullmatch(r'[A-Za-z0-9.,_-]{10,300}', site_id):
            raise GraphError('GRAPH_ERROR', 'biblioteka bez identyfikatora witryny')
        try:
            self.get_json(f'/sites/{site_id}?$select=id,displayName')
        except GraphError as exc:
            exc.level = 'SITE'
            raise
        verified += ['SITE', 'LIBRARY']
        try:
            self.get_json(self.item_path(location))
        except GraphError as exc:
            exc.level = 'SOURCE'
            raise
        return verified + ['SOURCE']
