$ErrorActionPreference = 'Stop'

Push-Location (Join-Path $PSScriptRoot '..\backend')
try {
    python -m pytest
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
} finally {
    Pop-Location
}

Push-Location (Join-Path $PSScriptRoot '..\frontend')
try {
    npm test
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
} finally {
    Pop-Location
}
