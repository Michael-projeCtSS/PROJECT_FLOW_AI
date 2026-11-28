"""Regenerate requirements.lock.txt (exact versions + sha256) from requirements.txt via pip's install report.

Usage (needs PyPI access):  .venv/Scripts/python.exe tools/update_lock.py
Then: pip install --require-hashes -r requirements.lock.txt ; pip check ; pytest. Review the diff before committing.
The lock is resolved for Python 3.12; platform-specific packages get explicit markers below.
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MARKERS = {'colorama': 'sys_platform == "win32"'}


def main() -> int:
    with tempfile.TemporaryDirectory() as tmp:
        report = Path(tmp) / 'report.json'
        subprocess.run([sys.executable, '-m', 'pip', 'install', '--disable-pip-version-check', '-q', '--dry-run',
                        '--ignore-installed', '--report', str(report), '-r', str(ROOT / 'requirements.txt')], check=True)
        items = json.loads(report.read_text(encoding='utf-8'))['install']
    lines = [f'# Reproducible environment lock for Python 3.12, generated {date.today().isoformat()} by tools/update_lock.py.',
             '# Source of truth for direct dependencies: requirements.txt. This file pins the full tree with hashes.',
             '# Install:    .venv/Scripts/python.exe -m pip install --require-hashes -r requirements.lock.txt',
             '# Regenerate: .venv/Scripts/python.exe tools/update_lock.py  (review the diff before committing)']
    for item in sorted(items, key=lambda i: i['metadata']['name'].lower()):
        name = item['metadata']['name'].lower().replace('_', '-')
        sha = item['download_info']['archive_info']['hashes']['sha256']
        marker = f' ; {MARKERS[name]}' if name in MARKERS else ''
        lines.append(f"{name}=={item['metadata']['version']}{marker} --hash=sha256:{sha}")
    (ROOT / 'requirements.lock.txt').write_text('\n'.join(lines) + '\n', encoding='utf-8', newline='\n')
    print(f'{len(items)} packages locked')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
