"""PF-011: release manifest of the exact tree being verified (Markdown on stdout).

    python tools/release_manifest.py --tested-sha <sha> --windows "624 passed, 5 skipped" \
        --linux "run 123: 624 passed, 6 skipped" [--windows-ci "run 123: ..."]

Reads the version, the schema versions and the dependency lock from the working tree; test results are passed in
explicitly (they come from real runs, never assumed). Offline.
"""
from __future__ import annotations

import argparse
import hashlib
import platform
import sqlite3
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from project_flow import ops  # noqa: E402
from project_flow.web.admin import APP_VERSION  # noqa: E402

MODULES = [('Silnik (P00–P03)', 'XLSX tylko do odczytu, snapshoty, diff, routing, raporty'),
           ('Aplikacja WWW', 'pulpity ról, ACL na polach i kartach (PF-001/PF-006)'),
           ('Control', 'konta, projekty, operator danych (PF-002)'),
           ('Connect', 'wiele źródeł, kreator 10 kroków, chronologia odczytów (PF-004)'),
           ('Zatwierdzenia, Automate, Scheduler', 'bez zmian funkcjonalnych'),
           ('Copilot i dostawcy AI', 'domyślnie tryb lokalny; projekcja ACL pól'),
           ('Źródła live', 'foldery, SharePoint (makiety); dwie aktualności (PF-013)'),
           ('Centrum korespondencji', 'Graph tylko odczyt, zaufany serwer odbiorczy (PF-003), partie (PF-010), bez wysyłki'),
           ('Operations', 'kopie weryfikowane i strumieniowe (PF-005/PF-012), blokada katalogu (PF-007)'),
           ('Integration Center', 'stan PARTIAL poczty jako połączenie')]


def git(*args: str) -> str:
    return subprocess.run(['git', *args], cwd=ROOT, capture_output=True, text=True, encoding='utf-8', check=True).stdout.strip()


def main(argv=None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument('--tested-sha', required=True, help='commit of the code tree the results below were produced on')
    p.add_argument('--windows', required=True, help='local Windows pytest result, e.g. "624 passed, 5 skipped"')
    p.add_argument('--linux', required=True, help='GitHub Actions Linux job result with its run id')
    p.add_argument('--windows-ci', default='', help='GitHub Actions Windows job result with its run id')
    a = p.parse_args(argv)
    versions = ops.expected_versions()
    lock = hashlib.sha256((ROOT / 'requirements.lock.txt').read_bytes()).hexdigest()
    code_diff = git('diff', '--name-only', a.tested_sha, 'HEAD', '--', 'project_flow', 'tests', 'requirements.lock.txt', 'pytest.ini')
    lines = [
        '# Manifest wydania — ProjectFlow AI ' + APP_VERSION, '',
        '| Pole | Wartość |', '|---|---|',
        f'| Wersja aplikacji | `{APP_VERSION}` |',
        f'| Gałąź kandydata | `{git("rev-parse", "--abbrev-ref", "HEAD")}` |',
        f'| Zweryfikowane drzewo kodu (SHA) | `{git("rev-parse", a.tested_sha)}` |',
        f'| Różnice kodu kandydata względem zweryfikowanego SHA | {"brak — kandydat dodaje wyłącznie dokumentację" if not code_diff else code_diff.replace(chr(10), ", ")} |',
        f'| Schemat danych / kontroli | v{versions["data"]} / v{versions["control"]} |',
        f'| Lock zależności (SHA-256) | `{lock}` |',
        f'| Python / SQLite (generowanie) | {platform.python_version()} / {sqlite3.sqlite_version} |', '',
        '## Wyniki testów', '', '| Środowisko | Wynik |', '|---|---|',
        f'| Windows 11, lokalnie (`python -X warn_default_encoding -m pytest -q`) | {a.windows} |',
        f'| Linux, GitHub Actions | {a.linux} |']
    if a.windows_ci:
        lines.append(f'| Windows, GitHub Actions | {a.windows_ci} |')
    lines += ['', 'Scenariusze: core CLI, DEMO (P02/P03), DEMO-D (scenariusz, end-to-end, harmonogram), DEMO-E — raporty w `docs/examples/` '
              'odtwarzalne (krok CI `git diff --exit-code`). UAT: `tests/test_uat.py`. Szczegóły: `VERIFY.md`, `AUDIT_REMEDIATION.md`.', '',
              '## Migracje', '', '| Baza | Wersje | Nowe |', '|---|---|---|',
              f'| dane | v1 → v{versions["data"]} | v11 `source_observations`, `source_checks.observation` (PF-004) |',
              f'| kontrola | v1 → v{versions["control"]} | v18 `source_operators` (PF-002); v19 `mail_settings.trusted_authserv_id` (PF-003) |', '',
              '## Moduły', '', '| Moduł | Stan w kandydacie |', '|---|---|']
    lines += [f'| {m} | {s} |' for m, s in MODULES]
    lines += ['', '## Ograniczenia', '',
              '- Integracje live (tenant, SharePoint, skrzynka, SMB, płatne AI) niezweryfikowane; brak wysyłki poczty.',
              '- Otwarte decyzje PO/IT: PF-002 dostęp awaryjny, PF-003 atestacja nagłówków, PF-006 pola współdzielone, PF-008 SLA, '
              'PF-012 nośnik i podpis kopii, PF-013 progi aktualności.',
              '- Scalenie do `main`, tag i wydanie GitHub wymagają osobnej decyzji PO.']
    print('\n'.join(lines))
    return 0


if __name__ == '__main__':
    sys.exit(main())
