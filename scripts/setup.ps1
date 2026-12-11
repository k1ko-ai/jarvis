# JARVIS 2.0 - one-time setup on Windows.
# Creates backend\.venv (Python 3.12), installs backend + frontend dependencies,
# and copies config\config.example.toml to config\config.toml if it does not exist.
# Run from the repository root:  .\scripts\setup.ps1
$ErrorActionPreference = 'Stop'
$Root = Resolve-Path (Join-Path $PSScriptRoot '..')

function Fail($Message) {
    Write-Host ''
    Write-Host "ERROR: $Message" -ForegroundColor Red
    exit 1
}

function Get-PyVersion([string[]]$Command) {
    # Returns e.g. '3.12', or $null. Native stderr must not stop the script.
    $oldPreference = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try {
        $exe = $Command[0]
        $pyArgs = @($Command | Select-Object -Skip 1) + @('-c', "import sys; print('%d.%d' % sys.version_info[:2])")
        $out = & $exe @pyArgs 2>$null
        if ($LASTEXITCODE -eq 0) { return "$out".Trim() }
    } catch {
    } finally {
        $ErrorActionPreference = $oldPreference
    }
    return $null
}

function Find-Python312 {
    # 1) The official python.org installer adds the 'py' launcher.
    if (Get-Command py -ErrorAction SilentlyContinue) {
        if ((Get-PyVersion @('py', '-3.12')) -eq '3.12') { return @('py', '-3.12') }
    }
    # 2) A real python.exe on PATH (not the Microsoft Store stub in WindowsApps).
    $cmd = Get-Command python -ErrorAction SilentlyContinue
    if ($cmd -and $cmd.Source -notlike '*\WindowsApps\*') {
        if ((Get-PyVersion @('python')) -eq '3.12') { return @('python') }
    }
    return $null
}

Write-Host '== JARVIS 2.0 setup ==' -ForegroundColor Cyan

# --- Python ---------------------------------------------------------------
$python = Find-Python312
if (-not $python) {
    Fail ("Python 3.12 not found. Install it from https://www.python.org/downloads/windows/ " +
          "(Windows installer 64-bit, tick 'Add python.exe to PATH') or run: " +
          "winget install Python.Python.3.12  - then close and reopen VS Code.")
}
Write-Host "Python 3.12 found: $($python -join ' ')"

$venv = Join-Path $Root 'backend\.venv'
$venvPython = Join-Path $venv 'Scripts\python.exe'
if (-not (Test-Path $venvPython)) {
    Write-Host 'Creating backend\.venv ...'
    $exe = $python[0]
    $pyArgs = @($python | Select-Object -Skip 1) + @('-m', 'venv', $venv)
    & $exe @pyArgs
    if ($LASTEXITCODE -ne 0) { Fail 'Could not create the virtual environment.' }
}

Write-Host 'Installing backend dependencies ...'
Push-Location (Join-Path $Root 'backend')
try {
    & $venvPython -m pip install --upgrade pip
    if ($LASTEXITCODE -ne 0) { Fail 'pip upgrade failed.' }
    & $venvPython -m pip install -e '.[dev]'
    if ($LASTEXITCODE -ne 0) { Fail 'Backend dependency installation failed.' }
} finally {
    Pop-Location
}

# --- Node.js --------------------------------------------------------------
if (-not (Get-Command npm -ErrorAction SilentlyContinue)) {
    Fail ("Node.js not found. Install the LTS version from https://nodejs.org " +
          "or run: winget install OpenJS.NodeJS.LTS  - then close and reopen VS Code.")
}
Write-Host "Node.js found: $(node --version)"

Write-Host 'Installing frontend dependencies ...'
Push-Location (Join-Path $Root 'frontend')
try {
    npm install
    if ($LASTEXITCODE -ne 0) { Fail 'npm install failed.' }
    Write-Host 'Installing Playwright Chromium and WebKit (iPhone engine) for the e2e tests ...'
    npx playwright install chromium webkit
    if ($LASTEXITCODE -ne 0) { Fail 'Playwright browser installation failed.' }
} finally {
    Pop-Location
}

# --- Local config ---------------------------------------------------------
$config = Join-Path $Root 'config\config.toml'
if (-not (Test-Path $config)) {
    Copy-Item (Join-Path $Root 'config\config.example.toml') $config
    Write-Host 'Created config\config.toml from the example (git-ignored).'
}

Write-Host ''
Write-Host 'Setup complete.' -ForegroundColor Green
Write-Host 'Next:  .\scripts\test.ps1   (run tests)'
Write-Host '       .\scripts\dev.ps1    (start backend + frontend, prints the launch link)'
