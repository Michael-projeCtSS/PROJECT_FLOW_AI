# ProjectFlow AI - local demo (synthetic data, no sending, listens on 127.0.0.1 only).
# Creates a NEW demo workspace under runtime\demo\session-* on every start; existing databases are never overwritten.
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) {
    Write-Host 'Missing .venv - see README.md (Start w Windows) to create it first.' -ForegroundColor Yellow
    exit 1
}
$env:PYTHONIOENCODING = 'utf-8'
Write-Host 'Starting ProjectFlow AI demo...'
Write-Host 'Open in your browser: http://127.0.0.1:8765/   (stop: Ctrl+C)' -ForegroundColor Cyan
& $python -m project_flow.web --demo --host 127.0.0.1 --port 8765
