"""Sprint 10 / ETAP B: reproducible build of the Windows x64 installer ProjectFlowAI-Setup-x64.exe.

    python tools/build_windows.py [--out dist] [--version 0.3.0-beta.1] [--compiler auto|roslyn|csc]

Inputs: the CPython 3.12 installation that runs this script (sys.base_prefix — the same interpreter the test suite runs
on), the runtime closure of the locked dependencies installed in the active environment (pytest and developer tools
excluded), the `project_flow` package, the launcher/installer C# sources and the icon. No network access, no secrets,
no user data: the payload is assembled from an allow-list and checked for secret-like files before packing.

Determinism: byte-code compiled with UNCHECKED_HASH and a stable source prefix, ZIP entries sorted with a fixed
timestamp, C# compiled with Roslyn /deterministic (when the .NET SDK is present; otherwise the .NET Framework compiler
that ships with Windows is used and the executables differ between builds — reported in build-manifest.json).
"""
from __future__ import annotations

import argparse
import compileall
import hashlib
import importlib.metadata as md
import io
import json
import os
import py_compile
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))  # project_flow for the schema versions recorded in release.json
PACK = ROOT / 'packaging' / 'windows'
FRAMEWORK = Path(os.environ.get('WINDIR', r'C:\Windows')) / 'Microsoft.NET' / 'Framework64' / 'v4.0.30319'
RUNTIME_ROOTS = ('fastapi', 'uvicorn', 'jinja2', 'openpyxl', 'tzdata', 'httpx', 'httpx2', 'anthropic', 'openai', 'ollama', 'truststore', 'colorama')
LIB_EXCLUDE = {'test', 'idlelib', 'tkinter', 'turtledemo', 'ensurepip', 'lib2to3', 'venv', 'site-packages', '__pycache__', 'pydoc_data'}
LIB_FILE_EXCLUDE = {'turtle.py'}
DLL_EXCLUDE = re.compile(r'^(_tkinter\.pyd|tcl\d+t?\.dll|tk\d+t?\.dll|_test.*\.pyd|.*_d\.pyd|xxlimited.*\.pyd)$', re.I)
CORE_FILES = ('python.exe', 'pythonw.exe', 'python3.dll', 'python312.dll', 'vcruntime140.dll', 'vcruntime140_1.dll', 'LICENSE.txt')
# secret-like files: forbidden anywhere; key material and secret files also outside the standard library
SECRET_ALWAYS = re.compile(r'(^|/)(\.env.*|.*\.pfx|.*\.p12|id_rsa.*|credentials.*\.json|.*\.kdbx)$', re.I)
SECRET_APP = re.compile(r'(^|/)(.*\.pem|.*\.key|secrets?\.(json|ya?ml|txt|ini|cfg))$', re.I)
PUBLIC_ALLOWED = {'runtime/sp/certifi/cacert.pem'}  # the public CA bundle of certifi
USER_DOCS = ('docs/USER_GUIDE.md', 'docs/ADMIN_GUIDE.md', 'docs/INSTALL.md', 'docs/UPGRADE.md', 'docs/MANAGEMENT_DEMO.md', 'docs/DEMO_ACCOUNTS.md',
             'docs/LICENSES.md')
EPOCH = (2026, 1, 1, 0, 0, 0)
PTH = 'Lib\nDLLs\nsp\nimport site\n'  # python312._pth: the runtime's whole module search path


def log(msg: str) -> None:
    print(msg, flush=True)


def runtime_distributions() -> list[md.Distribution]:
    dists = {d.metadata['Name'].lower().replace('_', '-'): d for d in md.distributions()}
    seen, stack = set(), list(RUNTIME_ROOTS)
    while stack:
        name = stack.pop().lower().replace('_', '-')
        if name in seen or name not in dists:
            continue
        seen.add(name)
        for req in dists[name].requires or []:
            if 'extra ==' in req:
                continue
            marker = req.split(';', 1)[1] if ';' in req else ''
            if 'platform_system' in marker and 'Windows' not in marker:
                continue
            stack.append(re.split(r'[ ;<>=!~\[(]', req)[0])
    missing = [r for r in RUNTIME_ROOTS if r.replace('_', '-') not in seen]
    if missing:
        raise SystemExit(f'Brak zależności wykonawczych w środowisku: {missing} — zainstaluj requirements.lock.txt.')
    return [dists[n] for n in sorted(seen)]


def copy_tree(src: Path, dst: Path, skip_dirs: set, skip_file=lambda p: False) -> None:
    for path in sorted(src.rglob('*')):
        rel = path.relative_to(src)
        if any(part in skip_dirs for part in rel.parts) or path.suffix in ('.pyc', '.pyo'):
            continue
        if path.is_file() and not skip_file(path):
            target = dst / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, target)


def build_runtime(stage: Path) -> dict:
    base = Path(sys.base_prefix)
    rt = stage / 'runtime'
    for name in CORE_FILES:
        if (base / name).exists():
            (rt).mkdir(parents=True, exist_ok=True)
            shutil.copyfile(base / name, rt / name)
    for dll in sorted((base / 'DLLs').iterdir()):
        if dll.is_file() and not DLL_EXCLUDE.match(dll.name):
            (rt / 'DLLs').mkdir(parents=True, exist_ok=True)
            shutil.copyfile(dll, rt / 'DLLs' / dll.name)
    copy_tree(base / 'Lib', rt / 'Lib', LIB_EXCLUDE, lambda p: p.name in LIB_FILE_EXCLUDE)
    # third-party packages in runtime/sp (short paths: Windows MAX_PATH), wired by python312._pth — which also makes the
    # runtime ignore PYTHONPATH/PYTHONHOME and any other Python on the machine
    site = rt / 'sp'
    (rt / 'python312._pth').write_text(PTH, encoding='ascii', newline='\n')
    site.mkdir(parents=True, exist_ok=True)
    dists = runtime_distributions()
    for dist in dists:
        root = Path(dist.locate_file(''))
        for f in dist.files or []:
            src = root / f
            if '__pycache__' in f.parts or src.suffix in ('.pyc', '.pyo') or not src.is_file() or f.parts[0] in ('..', 'bin', 'Scripts'):
                continue
            dst = site / f
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dst)
    return {'python': sys.version.split()[0], 'distributions': {d.metadata['Name']: d.version for d in dists}}


def build_app(stage: Path, version: str | None) -> str:
    site = stage / 'runtime' / 'sp'
    copy_tree(ROOT / 'project_flow', site / 'project_flow', {'__pycache__'})
    admin = site / 'project_flow' / 'web' / 'admin.py'
    text = admin.read_text(encoding='utf-8')
    current = re.search(r"APP_VERSION = '([^']+)'", text).group(1)
    if version and version != current:  # a labelled build (e.g. upgrade tests): the bundled program reports this version
        admin.write_text(text.replace(f"APP_VERSION = '{current}'", f"APP_VERSION = '{version}'"), encoding='utf-8', newline='\n')
    return version or current


def compile_bytecode(stage: Path) -> None:
    ok = True
    for sub in ('Lib', 'sp'):
        ok &= compileall.compile_dir(str(stage / 'runtime' / sub), quiet=2, ddir=f'ProjectFlowAI/runtime/{sub}', workers=0,
                                     invalidation_mode=py_compile.PycInvalidationMode.UNCHECKED_HASH)
    if not ok:
        log('Uwaga: część plików nie skompilowała się do kodu bajtowego (zostaną skompilowane przy starcie).')


def compiler(kind: str):
    dotnet = shutil.which('dotnet')
    roslyn = None
    if dotnet and kind in ('auto', 'roslyn'):
        sdks = sorted((Path(dotnet).resolve().parent / 'sdk').glob('*/Roslyn/bincore/csc.dll'))
        roslyn = sdks[-1] if sdks else None
    if roslyn:
        return 'roslyn', [dotnet, str(roslyn), '/deterministic', '/noconfig', '/nostdlib+', f'/reference:{FRAMEWORK / "mscorlib.dll"}']
    if kind == 'roslyn':
        raise SystemExit('Roslyn (.NET SDK) nie jest dostępny.')
    csc = FRAMEWORK / 'csc.exe'
    if not csc.exists():
        raise SystemExit('Brak kompilatora C# (.NET Framework 4.x).')
    return 'csc', [str(csc), '/noconfig']


def csharp(cc, out: Path, source: Path, refs: list[str], defines: str = '', resources: list[tuple[Path, str]] = ()) -> None:
    """One executable from its source and the shared look of the windows (Ui.cs)."""
    name, base = cc
    args = base + ['/nologo', '/target:winexe', '/platform:x64', '/optimize+', '/codepage:65001', f'/win32icon:{PACK / "projectflow.ico"}',
                   f'/out:{out}'] + [f'/reference:{FRAMEWORK / r}' for r in refs]
    if defines:
        args.append(f'/define:{defines}')
    for path, ident in resources:
        args.append(f'/resource:{path},{ident}')
    args += [str(source), str(PACK / 'Ui.cs')]
    result = subprocess.run(args, capture_output=True, text=True, encoding='utf-8', errors='replace')
    if result.returncode != 0:
        raise SystemExit(f'Kompilacja {source.name} nie powiodła się:\n{result.stdout}\n{result.stderr}')


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def pack(stage: Path, target: Path) -> tuple[int, int]:
    files = sorted(p for p in stage.rglob('*') if p.is_file())
    rels = [p.relative_to(stage).as_posix() for p in files]
    bad = [r for r in rels if r not in PUBLIC_ALLOWED and (SECRET_ALWAYS.search(r) or
           (SECRET_APP.search(r) and (not r.startswith(('runtime/Lib/', 'runtime/sp/')) or r.startswith('runtime/sp/project_flow/'))))]
    if bad:
        raise SystemExit(f'Pliki wyglądające na sekrety w pakiecie — budowanie przerwane: {bad[:5]}')
    manifest = ''.join(f'{sha256(p)}  {p.relative_to(stage).as_posix()}\n' for p in files)
    (stage / 'files.sha256').write_text(manifest, encoding='utf-8', newline='\n')
    files.append(stage / 'files.sha256')
    size = 0
    with zipfile.ZipFile(target, 'w', compression=zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for p in sorted(files, key=lambda x: x.relative_to(stage).as_posix()):
            info = zipfile.ZipInfo(p.relative_to(stage).as_posix(), EPOCH)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            data = p.read_bytes()
            size += len(data)
            z.writestr(info, data, compresslevel=9)
    return len(files), size


def git_commit() -> dict:
    try:
        commit = subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()
        dirty = bool(subprocess.run(['git', 'status', '--porcelain', '--', 'project_flow', 'packaging', 'tools'], cwd=ROOT, capture_output=True,
                                    text=True).stdout.strip())
        return {'commit': commit, 'dirty_sources': dirty}
    except (OSError, subprocess.CalledProcessError):
        return {'commit': None, 'dirty_sources': None}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    p.add_argument('--out', type=Path, default=ROOT / 'dist')
    p.add_argument('--work', type=Path, default=ROOT / 'build' / 'windows')
    p.add_argument('--version', default=None)
    p.add_argument('--compiler', default='auto', choices=('auto', 'roslyn', 'csc'))
    a = p.parse_args(argv)
    if os.name != 'nt':
        raise SystemExit('Instalator Windows buduje się na Windows (kompilator C# z .NET Framework).')
    shutil.rmtree(a.work, ignore_errors=True)
    stage = a.work / 'stage'
    stage.mkdir(parents=True)
    cc = compiler(a.compiler)
    log(f'Kompilator C#: {cc[0]}')
    info = build_runtime(stage)
    version = build_app(stage, a.version)
    log(f'Środowisko wykonawcze: Python {info["python"]}, {len(info["distributions"])} pakietów; wersja aplikacji {version}')
    compile_bytecode(stage)
    forms = ['System.dll', 'System.Drawing.dll', 'System.Windows.Forms.dll']
    csharp(cc, stage / 'ProjectFlow AI.exe', PACK / 'Launcher.cs', forms)
    csharp(cc, stage / 'Maintenance.exe', PACK / 'Setup.cs', forms + ['System.IO.Compression.dll', 'System.IO.Compression.FileSystem.dll'], 'MAINTENANCE')
    docs = stage / 'Dokumentacja'
    docs.mkdir()
    for rel in USER_DOCS:
        if (ROOT / rel).exists():
            shutil.copyfile(ROOT / rel, docs / Path(rel).name)
    (stage / 'LICENSES').mkdir()
    shutil.copyfile(Path(sys.base_prefix) / 'LICENSE.txt', stage / 'LICENSES' / 'Python-LICENSE.txt')
    from project_flow.ops import expected_versions
    release = {'product': 'ProjectFlow AI', 'version': version, 'schema': expected_versions(), 'python': info['python'],
               'distributions': info['distributions'], **git_commit()}
    (stage / 'release.json').write_text(json.dumps(release, indent=2, ensure_ascii=False, sort_keys=True), encoding='utf-8', newline='\n')
    payload = a.work / 'payload.zip'
    count, size = pack(stage, payload)
    log(f'Pakiet: {count} plików, {size >> 20} MB przed kompresją, {payload.stat().st_size >> 20} MB ZIP')
    a.out.mkdir(parents=True, exist_ok=True)
    setup = a.out / 'ProjectFlowAI-Setup-x64.exe'
    csharp(cc, setup, PACK / 'Setup.cs', forms + ['System.IO.Compression.dll', 'System.IO.Compression.FileSystem.dll'], 'SETUP',
           [(payload, 'payload.zip')])
    manifest = {**release, 'installer': setup.name, 'installer_sha256': sha256(setup), 'installer_bytes': setup.stat().st_size,
                'payload_sha256': sha256(payload), 'payload_files': count, 'payload_bytes': size, 'compiler': cc[0],
                'deterministic_executables': cc[0] == 'roslyn', 'signed': False}
    (a.out / 'build-manifest.json').write_text(json.dumps(manifest, indent=2, ensure_ascii=False, sort_keys=True), encoding='utf-8', newline='\n')
    (a.out / 'SHA256SUMS.txt').write_text(f'{manifest["installer_sha256"]}  {setup.name}\n', encoding='utf-8', newline='\n')
    log(f'Gotowe: {setup} ({setup.stat().st_size >> 20} MB), SHA-256 {manifest["installer_sha256"]}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
