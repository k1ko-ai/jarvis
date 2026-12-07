# JARVIS 2.0 - check that phone access is as closed as designed (Phase 3M).
# JARVIS must be reachable only inside your tailnet, over HTTPS, through
# "tailscale serve" to the backend on 127.0.0.1. Funnel and port forwarding are forbidden.
# Run from the repository root:  .\scripts\tailscale-check.ps1   (optional: -Port 8000)
param([int]$Port = 8000)
$ErrorActionPreference = 'Stop'
$Root = Resolve-Path (Join-Path $PSScriptRoot '..')
$venvPython = Join-Path $Root 'backend\.venv\Scripts\python.exe'

$tailscale = (Get-Command tailscale -ErrorAction SilentlyContinue).Source
if (-not $tailscale) {
    $candidate = Join-Path $env:ProgramFiles 'Tailscale\tailscale.exe'
    if (Test-Path $candidate) { $tailscale = $candidate }
}
if (-not $tailscale) {
    Write-Host 'ERROR: Tailscale is not installed (tailscale.exe not found).' -ForegroundColor Red
    exit 1
}

$statusFile = Join-Path ([System.IO.Path]::GetTempPath()) ("jarvis-serve-status-{0}.json" -f [guid]::NewGuid())
try {
    $status = & $tailscale serve status --json
    Set-Content -Path $statusFile -Value ($status -join "`n") -Encoding utf8
    $listen = @(Get-NetTCPConnection -State Listen -LocalPort $Port -ErrorAction SilentlyContinue |
        Select-Object -ExpandProperty LocalAddress -Unique)
    $arguments = @('-m', 'app.ops.tailscale_check', '--status', $statusFile, '--port', $Port)
    foreach ($address in $listen) { $arguments += @('--listen', $address) }
    Push-Location (Join-Path $Root 'backend')
    try {
        & $venvPython @arguments
        $code = $LASTEXITCODE
    } finally {
        Pop-Location
    }
} finally {
    Remove-Item $statusFile -ErrorAction SilentlyContinue
}
if ($code -eq 0) { Write-Host 'PASS' -ForegroundColor Green } else { Write-Host 'FAIL: fix the lines above' -ForegroundColor Red }
exit $code
