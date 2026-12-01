# ProjectFlow AI - local demo (synthetic data, no sending, listens on 127.0.0.1 only).
# Creates a NEW demo workspace under runtime\demo\session-* on every start, with NEW one-time passwords; existing
# databases are never overwritten. The port is 8765 when free, otherwise the next free one (a previous demo or an
# installed ProjectFlow AI keeps its own port): use the address printed below, where the login page lists the accounts
# of THIS session.
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) {
    Write-Host 'Missing .venv - see README.md (Start w Windows) to create it first.' -ForegroundColor Yellow
    exit 1
}
$env:PYTHONIOENCODING = 'utf-8'
Write-Host 'Starting ProjectFlow AI demo... (stop: Ctrl+C)'
Write-Host 'Open the address printed below; the login page lists the demo accounts of this session.' -ForegroundColor Cyan
& $python -m project_flow.web --demo --host 127.0.0.1
