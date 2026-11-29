"""API keys outside the repository and the databases — read-only access for the application.

Sources, in order: an injected environment variable `PROJECT_FLOW_AI_<NAME>_API_KEY` (set by the launcher/service
account), then the Windows Credential Manager generic credential `ProjectFlowAI/<name>` (created by the administrator
with `cmdkey /generic:ProjectFlowAI/<name> /user:api /pass` — the prompt keeps the key out of shell history).
The application never writes, displays, logs or stores a key; the UI only shows whether one is present and where.
Standard SDK variables (`ANTHROPIC_API_KEY`, `OPENAI_API_KEY`) are deliberately ignored, so a developer's personal key
is never picked up by accident. Untested boundary: reading a real Credential Manager entry (CI runs on Linux).
"""
from __future__ import annotations

import os
import re
import sys

NAMES = ('anthropic', 'openai', 'graph')  # graph: client secret of the Microsoft Graph app registration (ETAP D/E)
TARGET = 'ProjectFlowAI/{name}'


def env_name(name: str) -> str:
    return 'PROJECT_FLOW_AI_GRAPH_CLIENT_SECRET' if name == 'graph' else f'PROJECT_FLOW_AI_{name.upper()}_API_KEY'


def _windows_read(target: str) -> str | None:
    """CredReadW for a generic credential; None when absent or not on Windows. The value never leaves this process."""
    if sys.platform != 'win32':
        return None
    import ctypes
    from ctypes import wintypes

    class CREDENTIAL(ctypes.Structure):
        _fields_ = [('Flags', wintypes.DWORD), ('Type', wintypes.DWORD), ('TargetName', wintypes.LPWSTR),
                    ('Comment', wintypes.LPWSTR), ('LastWritten', wintypes.FILETIME), ('CredentialBlobSize', wintypes.DWORD),
                    ('CredentialBlob', ctypes.POINTER(ctypes.c_ubyte)), ('Persist', wintypes.DWORD), ('AttributeCount', wintypes.DWORD),
                    ('Attributes', ctypes.c_void_p), ('TargetAlias', wintypes.LPWSTR), ('UserName', wintypes.LPWSTR)]

    advapi = ctypes.WinDLL('advapi32', use_last_error=True)
    advapi.CredReadW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.POINTER(ctypes.POINTER(CREDENTIAL))]
    advapi.CredReadW.restype = wintypes.BOOL
    advapi.CredFree.argtypes = [ctypes.c_void_p]
    pointer = ctypes.POINTER(CREDENTIAL)()
    if not advapi.CredReadW(target, 1, 0, ctypes.byref(pointer)):  # 1 = CRED_TYPE_GENERIC
        return None
    try:
        size = pointer.contents.CredentialBlobSize
        return decode_blob(bytes(pointer.contents.CredentialBlob[:size])) if size else None
    finally:
        advapi.CredFree(pointer)


def decode_blob(blob: bytes) -> str | None:
    """cmdkey stores the password as UTF-16LE; other tools may store UTF-8. Keys are printable ASCII."""
    for encoding in ('utf-16-le', 'utf-8'):
        try:
            text = blob.decode(encoding).strip('\x00').strip()
        except UnicodeDecodeError:
            continue
        if text and re.fullmatch(r'[\x21-\x7e]{8,512}', text):
            return text
    return None


def get(name: str, environ=None, reader=_windows_read) -> tuple[str | None, str | None]:
    """(secret, source) where source is 'ENV' or 'WINCRED'; (None, None) when no valid key is available."""
    if name not in NAMES:
        return None, None
    environ = os.environ if environ is None else environ
    value = (environ.get(env_name(name)) or '').strip()
    if value and re.fullmatch(r'[\x21-\x7e]{8,512}', value):
        return value, 'ENV'
    value = reader(TARGET.format(name=name))
    return (value, 'WINCRED') if value else (None, None)


def status(name: str | None, environ=None, reader=_windows_read) -> dict:
    """What the UI may show: presence and source only, never any part of the key."""
    if name is None:
        return {'required': False, 'present': True, 'source': None}
    _, source = get(name, environ, reader)
    return {'required': True, 'present': source is not None, 'source': source, 'env': env_name(name), 'target': TARGET.format(name=name)}


def redact(text: str, *secrets: str | None) -> str:
    for s in secrets:
        if s:
            text = text.replace(s, '[REDACTED]')
    return text
