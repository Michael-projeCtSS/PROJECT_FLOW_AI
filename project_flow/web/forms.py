"""PF-008: request bodies for handlers that run in the thread pool.

FastAPI runs a plain `def` endpoint in its thread pool, so blocking work (XLSX parsing, file and Graph I/O, AI calls,
backups, job runs) does not stall the event loop and every other user's request. Such an endpoint receives the body
through the async dependency `body_of` (awaited on the event loop before the endpoint starts) and checks the form and
its CSRF token with `parse_form` — the same rules as the async `read_form`.
"""
from __future__ import annotations

from urllib.parse import parse_qs

from fastapi import Request

from . import auth, data


async def body_of(request: Request) -> bytes:
    return await request.body()


def parse_form(body: bytes, user: dict, limit: int | None = None) -> dict[str, list[str]]:
    parsed = parse_qs((body if limit is None else body[:limit]).decode('utf-8', 'replace'), keep_blank_values=True)
    if not auth.same((parsed.get('csrf') or [''])[0], user['csrf']):
        raise data.Forbidden('csrf')
    return parsed
