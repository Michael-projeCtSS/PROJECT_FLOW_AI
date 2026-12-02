"""Sprint 10 / ETAP F: organisation settings — a closed set of keys, each validated, each change audited.

Only settings with a real effect are offered:
- `working_days` — the reminder window "termin za N dni" counts working days;
- `business_max_age_days` — the organisation default of the business-freshness threshold (PF-013) for projects without
  their own `workflow.freshness`;
- `default_template` / `default_status` — what the new-project wizard proposes;
- the organisation logo (PNG only, small, validated) shown next to the product identity;
- the backup policy lives in config.json (LOCAL home) and is changed through `set_backup_policy`.
Presentation time zone is Europe/Warsaw (internally UTC) — not configurable in this version.
Secrets never go here (integration keys: Windows Credential Manager / process variables).
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
import struct
from datetime import date, timedelta

from . import control

DEFAULTS = {'working_days': [0, 1, 2, 3, 4], 'business_max_age_days': 14, 'default_template': 'automation', 'default_status': 'PLANNED'}
DAY_NAMES = ('poniedziałek', 'wtorek', 'środa', 'czwartek', 'piątek', 'sobota', 'niedziela')
LOGO_MAX_BYTES, LOGO_MAX_SIDE = 256 * 1024, 1024


class SettingError(ValueError):
    pass


def _validate(key: str, value):
    from .project_templates import TEMPLATES
    if key == 'working_days':
        days = sorted({int(d) for d in value})
        if not days or any(d < 0 or d > 6 for d in days):
            raise SettingError('Wybierz co najmniej jeden dzień roboczy.')
        return days
    if key == 'business_max_age_days':
        v = int(value)
        if not 1 <= v <= 90:
            raise SettingError('Próg aktualności biznesowej: od 1 do 90 dni.')
        return v
    if key == 'default_template':
        if value not in TEMPLATES:
            raise SettingError('Nieznany szablon projektu.')
        return value
    if key == 'default_status':
        if value not in ('PLANNED', 'ACTIVE'):
            raise SettingError('Status nowego projektu: PLANNED albo ACTIVE.')
        return value
    raise SettingError('Nieznane ustawienie organizacji.')  # e.g. no way to widen the shared device-card fields from here


def all_settings(conn: sqlite3.Connection) -> dict:
    out = dict(DEFAULTS)
    try:
        for key, value in conn.execute('SELECT key, value_json FROM org_settings'):
            if key in DEFAULTS:
                out[key] = json.loads(value)
    except sqlite3.OperationalError:  # before the v23 migration
        pass
    return out


def get(conn: sqlite3.Connection, key: str):
    return all_settings(conn)[key]


def explicit(conn: sqlite3.Connection, key: str):
    """The value only when the organisation SET it (None = keep the built-in behaviour)."""
    try:
        row = conn.execute('SELECT value_json FROM org_settings WHERE key = ?', (key,)).fetchone()
    except sqlite3.OperationalError:
        return None
    return json.loads(row[0]) if row else None


def set_setting(conn: sqlite3.Connection, actor: dict, key: str, value) -> None:
    control.require_admin(actor)
    if key not in DEFAULTS:
        raise SettingError('Nieznane ustawienie organizacji.')
    try:
        clean = _validate(key, value)
    except (TypeError, ValueError) as exc:
        raise SettingError(str(exc) if isinstance(exc, SettingError) else 'Nieprawidłowa wartość ustawienia.') from exc
    old = get(conn, key)
    if clean == old:
        return
    with control._tx(conn, actor):
        conn.execute('INSERT INTO org_settings VALUES (?, ?, ?, ?) ON CONFLICT (key) DO UPDATE SET value_json = excluded.value_json, '
                     'updated_at = excluded.updated_at, updated_by = excluded.updated_by',
                     (key, json.dumps(clean), control._now(), actor['username']))
        control.audit(conn, actor, 'ORG_SETTING_CHANGED', target=key, old={'value': old}, new={'value': clean})


def working_days_until(today: date, due: date, workdays: list[int]) -> int:
    """Working days from today (exclusive) to the due date (inclusive); 0 when due today."""
    days, d = 0, today
    while d < due:
        d += timedelta(days=1)
        if d.weekday() in workdays:
            days += 1
    return days


# --- organisation logo ------------------------------------------------------------------------------------------------

def _png_size(data: bytes) -> tuple[int, int]:
    if len(data) < 33 or data[:8] != b'\x89PNG\r\n\x1a\n' or data[12:16] != b'IHDR':
        raise SettingError('Logo: dozwolony jest wyłącznie plik PNG.')
    return struct.unpack('>II', data[16:24])


def set_logo(conn: sqlite3.Connection, actor: dict, data: bytes) -> str:
    control.require_admin(actor)
    if not data or len(data) > LOGO_MAX_BYTES:
        raise SettingError(f'Logo: plik PNG do {LOGO_MAX_BYTES // 1024} KB.')
    width, height = _png_size(data)
    if not (1 <= width <= LOGO_MAX_SIDE and 1 <= height <= LOGO_MAX_SIDE):
        raise SettingError(f'Logo: wymiary do {LOGO_MAX_SIDE}×{LOGO_MAX_SIDE} px.')
    digest = hashlib.sha256(data).hexdigest()
    with control._tx(conn, actor):
        conn.execute("INSERT INTO org_assets VALUES ('logo', 'image/png', ?, ?, ?, ?) ON CONFLICT (name) DO UPDATE SET data = excluded.data, "
                     'sha256 = excluded.sha256, updated_at = excluded.updated_at, updated_by = excluded.updated_by',
                     (data, digest, control._now(), actor['username']))
        control.audit(conn, actor, 'ORG_LOGO_CHANGED', target='logo', new={'sha256': digest, 'bytes': len(data), 'size': f'{width}x{height}'})
    return digest


def remove_logo(conn: sqlite3.Connection, actor: dict) -> None:
    control.require_admin(actor)
    with control._tx(conn, actor):
        if conn.execute("DELETE FROM org_assets WHERE name = 'logo'").rowcount:
            control.audit(conn, actor, 'ORG_LOGO_REMOVED', target='logo')


def logo(conn: sqlite3.Connection) -> tuple[bytes, str] | None:
    try:
        row = conn.execute("SELECT data, sha256 FROM org_assets WHERE name = 'logo'").fetchone()
    except sqlite3.OperationalError:
        return None
    return (bytes(row[0]), row[1]) if row else None


# --- backup policy (config.json of the LOCAL home) --------------------------------------------------------------------

def set_backup_policy(conn: sqlite3.Connection, actor: dict, lay, keep: int, hours: int) -> dict:
    from . import ops
    control.require_admin(actor)
    if not (1 <= int(keep) <= 100) or not (0 <= int(hours) <= 168):
        raise SettingError('Kopie: zachowaj od 1 do 100 kopii; automatyczna kopia co 0–168 godzin (0 = wyłączona).')
    cfg = json.loads(lay.config.read_text(encoding='utf-8'))
    old = {'backup_keep': cfg.get('backup_keep', ops.DEFAULTS['backup_keep']), 'auto_backup_hours': cfg.get('auto_backup_hours', ops.DEFAULTS['auto_backup_hours'])}
    new = {'backup_keep': int(keep), 'auto_backup_hours': int(hours)}
    ops.validate_config({**cfg, **new})
    ops._atomic_write(lay.config, json.dumps({**cfg, **new}, indent=2, ensure_ascii=False))
    control.audit(conn, actor, 'BACKUP_POLICY_CHANGED', target='config.json', old=old, new=new)
    return new
