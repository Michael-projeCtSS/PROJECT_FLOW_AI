"""Licences of the locked dependencies (requirements.lock.txt), read from the installed package metadata.

    python tools/licenses.py > docs/LICENSES-dependencies.md

Offline: only the local environment's metadata (importlib.metadata) is read; nothing is downloaded.
"""
from __future__ import annotations

import re
import sys
from importlib import metadata
from pathlib import Path

LOCK = Path(__file__).resolve().parents[1] / 'requirements.lock.txt'


def licence(dist: metadata.Distribution) -> str:
    meta = dist.metadata
    expression = meta.get('License-Expression')
    if expression:
        return expression.strip()
    classifiers = [c.split('::')[-1].strip() for c in meta.get_all('Classifier') or [] if c.startswith('License ::')]
    if classifiers:
        return '; '.join(dict.fromkeys(classifiers))
    text = (meta.get('License') or '').strip().splitlines()
    return text[0][:80] if text and text[0] else 'brak w metadanych — sprawdź źródło'


def main() -> int:
    pins = re.findall(r'^([A-Za-z0-9_.-]+)==([^\s;]+)', LOCK.read_text(encoding='utf-8'), re.M)
    rows = []
    for name, version in sorted(pins, key=lambda p: p[0].lower()):
        try:
            dist = metadata.distribution(name)
            installed, lic = dist.version, licence(dist)
        except metadata.PackageNotFoundError:
            installed, lic = 'nie zainstalowano', '—'
        rows.append(f'| {name} | {version} | {installed} | {lic} |')
    print('| Pakiet | Wersja w locku | Zainstalowana | Licencja (metadane pakietu) |')
    print('|---|---|---|---|')
    print('\n'.join(rows))
    return 0


if __name__ == '__main__':
    sys.exit(main())
