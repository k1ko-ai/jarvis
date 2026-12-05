$ErrorActionPreference = 'Stop'

Push-Location (Join-Path $PSScriptRoot '..\backend')
try {
    python -m pip install -e '.[dev]'
} finally {
    Pop-Location
}

Push-Location (Join-Path $PSScriptRoot '..\frontend')
try {
    npm install
} finally {
    Pop-Location
}

Write-Host 'Dependencies installed. Start backend and frontend in separate terminals; use npm run tauri -- dev for the desktop shell.'
