$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Push-Location $Root
try {
    $Python = Join-Path $Root ".venv\Scripts\python.exe"
    if (-not (Test-Path $Python)) {
        & py -3.12 -m venv .venv
        if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    }
    & $Python -m scripts.finalize_portfolio --check-dependencies
    if ($LASTEXITCODE -ne 0) {
        & $Python -m pip --disable-pip-version-check install -r requirements-portfolio.txt
        if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    }
    & $Python -m pip check
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    & $Python -m scripts.finalize_portfolio
    exit $LASTEXITCODE
}
finally {
    Pop-Location
}
