param([switch]$PublicOnly, [switch]$NoOpen)
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Push-Location $Root
try {
    $Python = Join-Path $Root ".venv\Scripts\python.exe"
    if (-not (Test-Path $Python)) {
        & py -3.12 -m venv .venv
        if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    }
    & $Python -m pip --disable-pip-version-check install -r requirements-presentation.txt
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    $Arguments = @("-m", "scripts.repair_powerbi")
    if ($PublicOnly) { $Arguments += "--public-only" }
    if ($NoOpen) { $Arguments += "--no-open" }
    & $Python @Arguments
    exit $LASTEXITCODE
}
finally {
    Pop-Location
}
