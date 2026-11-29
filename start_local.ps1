# ProjectFlow AI - persistent LOCAL mode (listens on 127.0.0.1 only, no sending, Excel sources read-only).
# Data, backups and logs live in %LOCALAPPDATA%\ProjectFlowAI (or $env:PROJECTFLOW_HOME). On the first start the console
# shows a one-time code for creating the first administrator. Backups: python -m project_flow.ops backup
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) {
    Write-Host 'Missing .venv - see README.md (Start w Windows) to create it first.' -ForegroundColor Yellow
    exit 1
}
$env:PYTHONIOENCODING = 'utf-8'
Write-Host 'Starting ProjectFlow AI (LOCAL)...'
Write-Host 'Open in your browser: http://127.0.0.1:8765/   (stop: Ctrl+C)' -ForegroundColor Cyan
& $python -m project_flow.web --local
exit $LASTEXITCODE
