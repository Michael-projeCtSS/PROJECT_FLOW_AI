"""Sprint 10 / ETAP C: the control channel between the Windows launcher and a LOCAL instance.

- `runtime.json` in the data directory (readable only by the OS user who owns the profile): PID, port, version, a
  fingerprint of the instance identity and a random control token. Removed when the server stops.
- `GET /healthz` (no login) answers the version and the instance fingerprint, so the launcher opens a port only when the
  service behind it is THIS installation — never because something answers on the port.
- `POST /__ops/shutdown` requires the token in the `X-PF-Control` header. A web page cannot read the token and cannot send
  a custom header cross-origin without CORS consent (which the application never gives).
- Port: the configured one when free, otherwise the first free port of a small range — a foreign process is never stopped.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import socket
from datetime import datetime, timezone
from pathlib import Path

PORT_SPAN = 35
TOKEN_RE = re.compile(r'[A-Za-z0-9_-]{8,64}')


class ControlError(RuntimeError):
    pass


def fingerprint(instance_id: str) -> str:
    return hashlib.sha256(('projectflow-instance:' + (instance_id or '')).encode()).hexdigest()[:16]


def port_free(host: str, port: int) -> bool:
    with socket.socket(socket.AF_INET6 if ':' in host else socket.AF_INET, socket.SOCK_STREAM) as s:
        if os.name == 'nt':
            s.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)  # a real conflict, not a shared bind
        try:
            s.bind((host, port))
        except OSError:
            return False
    return True


def choose_port(host: str, preferred: int, span: int = PORT_SPAN) -> int:
    for port in range(preferred, preferred + span):
        if port_free(host, port):
            return port
    raise ControlError(f'Porty {preferred}–{preferred + span - 1} są zajęte przez inne programy — zwolnij port albo zmień go w ustawieniach.')


def setup_token(env_value: str | None) -> str:
    """The first-run code: the launcher may supply it (it shows it in its own window); otherwise a random one."""
    if env_value and TOKEN_RE.fullmatch(env_value):
        return env_value
    return secrets.token_urlsafe(9)


def runtime_path(home: Path) -> Path:
    return Path(home) / 'runtime.json'


def write_runtime(home: Path, *, port: int, host: str, version: str, mode: str, instance_id: str, token: str) -> dict:
    data = {'pid': os.getpid(), 'host': host, 'port': port, 'version': version, 'mode': mode, 'instance': fingerprint(instance_id),
            'control_token': token, 'started_at': datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}
    path = runtime_path(home)
    tmp = path.with_name(path.name + f'.{secrets.token_hex(4)}.tmp')
    tmp.write_text(json.dumps(data, indent=2), encoding='utf-8')
    os.replace(tmp, path)
    return data


def clear_runtime(home: Path, token: str) -> None:
    """Remove runtime.json only if it is still ours (a second start must not delete the first one's file)."""
    path = runtime_path(home)
    try:
        if json.loads(path.read_text(encoding='utf-8')).get('control_token') == token:
            path.unlink()
    except (OSError, ValueError):
        pass


def read_runtime(home: Path) -> dict | None:
    try:
        return json.loads(runtime_path(home).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None


STDIO_LOG_LIMIT = 5 * 1024 * 1024


def redirect_stdio(path: Path) -> None:
    """A server started by the launcher writes its console output to its own log file (`--stdio-log`): it never depends
    on the launcher's pipes, because the launcher may exit while the application keeps running. One rotation at 5 MB."""
    import sys
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        if path.stat().st_size > STDIO_LOG_LIMIT:
            os.replace(path, path.with_name(path.name + '.1'))
    except OSError:
        pass  # missing, or held by another reader: append to it
    log = open(path, 'a', encoding='utf-8', buffering=1)  # noqa: SIM115 - kept for the process lifetime
    for fd in (1, 2):
        os.dup2(log.fileno(), fd)  # also C-level writes (uvicorn, interpreter errors at exit)
    sys.stdout = sys.stderr = log
