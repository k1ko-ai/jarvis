# JARVIS 2.0 - UZ-1 text test (docs/phase-plans/phase-uz1.md, section 3).
# Sends the same made-up client questions to several models and writes uz-eval.xlsx with the
# answers under letters A, B, C ... for the owner's marks. Runs only after the owner's "da":
# it spends real money, at most 5 USD (D-76), and stops before the limit.
# Keys are read from the owner's JARVIS, read-only. Nothing is written to the JARVIS database.
#
#   .\scripts\uz-eval.ps1 -DataDir <copy of .jarvis-data> -Out <folder> `
#       -Model k1ko-claude:claude-sonnet-5-5, k1ko-claude:claude-opus-5-5
#   .\scripts\uz-eval.ps1 -Score -Out <folder>      -> averages per model, after the marks
param(
    [string]$DataDir,
    [string[]]$Model,
    [string[]]$Price,
    [double]$LimitUsd = 5,
    [Parameter(Mandatory = $true)]
    [string]$Out,
    [switch]$Score
)
$ErrorActionPreference = 'Stop'
$Root = Resolve-Path (Join-Path $PSScriptRoot '..')
$venvPython = Join-Path $Root 'backend\.venv\Scripts\python.exe'
if (-not (Test-Path $venvPython)) {
    Write-Host 'ERROR: backend\.venv not found. Run .\scripts\setup.ps1 first.' -ForegroundColor Red
    exit 1
}

if ($Score) {
    $arguments = @('-m', 'app.eval.uz_eval', 'score', '--out', $Out)
} else {
    if (-not $DataDir -or -not $Model) {
        Write-Host 'Usage: .\scripts\uz-eval.ps1 -DataDir <copy> -Model provider:model,... -Out <folder>' -ForegroundColor Yellow
        exit 2
    }
    $arguments = @('-m', 'app.eval.uz_eval', 'run', '--data-dir', $DataDir, '--out', $Out, '--limit-usd', $LimitUsd)
    foreach ($m in $Model) { $arguments += @('--model', $m) }
    foreach ($p in $Price) { $arguments += @('--price', $p) }
}

Push-Location (Join-Path $Root 'backend')
try {
    & $venvPython @arguments
    exit $LASTEXITCODE
} finally {
    Pop-Location
}
