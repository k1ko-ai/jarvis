# JARVIS 2.0 - store a provider API key in Windows Credential Manager.
# The key is typed or pasted at a hidden prompt: it never appears on screen,
# in PowerShell history, in a file or on the command line.
#
#   .\scripts\set-secret.ps1 openai          -> provider.openai.api_key
#   .\scripts\set-secret.ps1 anthropic
#   .\scripts\set-secret.ps1 google
#   .\scripts\set-secret.ps1 openai -Delete  -> remove the key
#   .\scripts\set-secret.ps1 -Name some.other.secret
param(
    [Parameter(Position = 0)]
    [ValidateSet('openai', 'anthropic', 'google')]
    [string]$Provider,
    [string]$Name,
    [switch]$Delete
)
$ErrorActionPreference = 'Stop'
$Root = Resolve-Path (Join-Path $PSScriptRoot '..')
$venvPython = Join-Path $Root 'backend\.venv\Scripts\python.exe'

if (-not (Test-Path $venvPython)) {
    Write-Host 'ERROR: backend\.venv not found. Run .\scripts\setup.ps1 first.' -ForegroundColor Red
    exit 1
}
if ($Provider) { $Name = "provider.$Provider.api_key" }
if (-not $Name) {
    Write-Host 'Usage: .\scripts\set-secret.ps1 openai|anthropic|google [-Delete]' -ForegroundColor Yellow
    exit 2
}

$arguments = @('-m', 'app.ops.set_secret', $Name)
if ($Delete) { $arguments += '--delete' }

Push-Location (Join-Path $Root 'backend')
try {
    & $venvPython @arguments
    exit $LASTEXITCODE
} finally {
    Pop-Location
}
