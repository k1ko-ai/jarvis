# JARVIS 2.0 - run all automated tests on Windows.
# Run from the repository root:  .\scripts\test.ps1
$ErrorActionPreference = 'Stop'
$Root = Resolve-Path (Join-Path $PSScriptRoot '..')
$venvPython = Join-Path $Root 'backend\.venv\Scripts\python.exe'

if (-not (Test-Path $venvPython)) {
    Write-Host 'ERROR: backend\.venv not found. Run .\scripts\setup.ps1 first.' -ForegroundColor Red
    exit 1
}

Write-Host '== Backend lint (ruff, mypy) and tests (pytest) ==' -ForegroundColor Cyan
Push-Location (Join-Path $Root 'backend')
try {
    & $venvPython -m ruff check .
    if ($LASTEXITCODE -ne 0) { Write-Host 'Ruff lint FAILED' -ForegroundColor Red; exit $LASTEXITCODE }
    & $venvPython -m ruff format --check .
    if ($LASTEXITCODE -ne 0) { Write-Host 'Ruff format FAILED (run: python -m ruff format .)' -ForegroundColor Red; exit $LASTEXITCODE }
    & $venvPython -m mypy
    if ($LASTEXITCODE -ne 0) { Write-Host 'Mypy FAILED' -ForegroundColor Red; exit $LASTEXITCODE }
    & $venvPython -m pytest
    if ($LASTEXITCODE -ne 0) { Write-Host 'Backend tests FAILED' -ForegroundColor Red; exit $LASTEXITCODE }
} finally {
    Pop-Location
}

Write-Host '== Frontend tests (vitest) and type check ==' -ForegroundColor Cyan
Push-Location (Join-Path $Root 'frontend')
try {
    npm run lint
    if ($LASTEXITCODE -ne 0) { Write-Host 'ESLint FAILED' -ForegroundColor Red; exit $LASTEXITCODE }
    npm test
    if ($LASTEXITCODE -ne 0) { Write-Host 'Frontend tests FAILED' -ForegroundColor Red; exit $LASTEXITCODE }
    npx tsc --noEmit
    if ($LASTEXITCODE -ne 0) { Write-Host 'TypeScript check FAILED' -ForegroundColor Red; exit $LASTEXITCODE }
    Write-Host '== End-to-end tests (Playwright: desktop 1280x800 and phone 390x844) ==' -ForegroundColor Cyan
    npm run test:e2e
    if ($LASTEXITCODE -ne 0) { Write-Host 'E2E tests FAILED' -ForegroundColor Red; exit $LASTEXITCODE }
} finally {
    Pop-Location
}

Write-Host ''
Write-Host 'ALL TESTS PASSED' -ForegroundColor Green
