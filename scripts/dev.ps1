# JARVIS 2.0 - start the backend and the frontend dev server in two windows,
# then open the UI in the browser. Close the windows to stop.
# Run from the repository root:  .\scripts\dev.ps1
$ErrorActionPreference = 'Stop'
$Root = Resolve-Path (Join-Path $PSScriptRoot '..')
$venvPython = Join-Path $Root 'backend\.venv\Scripts\python.exe'

if (-not (Test-Path $venvPython)) {
    Write-Host 'ERROR: backend\.venv not found. Run .\scripts\setup.ps1 first.' -ForegroundColor Red
    exit 1
}

$backendDir = Join-Path $Root 'backend'
$frontendDir = Join-Path $Root 'frontend'

Start-Process powershell -WorkingDirectory $backendDir -ArgumentList @(
    '-NoExit', '-Command', "`$Host.UI.RawUI.WindowTitle = 'JARVIS backend'; `$env:JARVIS_LAUNCH_URL_BASE = 'http://127.0.0.1:1420'; & '$venvPython' -m app.main"
)
Start-Process powershell -WorkingDirectory $frontendDir -ArgumentList @(
    '-NoExit', '-Command', "`$Host.UI.RawUI.WindowTitle = 'JARVIS frontend'; npm run dev"
)

Write-Host ''
Write-Host 'Backend:  http://127.0.0.1:8000/api/v1/health'
Write-Host 'Frontend: http://127.0.0.1:1420'
Write-Host ''
Write-Host 'To connect this browser, open the one-time launch link printed in the' -ForegroundColor Yellow
Write-Host '"JARVIS backend" window (valid 5 minutes, works once).' -ForegroundColor Yellow
Write-Host 'A new link is printed every time the backend starts.'
