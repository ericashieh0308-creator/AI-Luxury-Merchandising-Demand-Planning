param(
    [ValidateSet("quick", "standard", "research")][string]$Mode = "standard",
    [ValidateRange(1,8)][int]$Workers = 1,
    [switch]$FixtureOnly
)
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Push-Location $Root
try {
    $Python = Join-Path $Root ".venv\Scripts\python.exe"
    if (-not (Test-Path $Python)) {
        & py -3.12 -m venv .venv
        if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    }
    $Arguments = @("-m", "scripts.forecast_phase3", "--mode", $Mode, "--workers", "$Workers")
    if ($FixtureOnly) { $Arguments += "--fixture-only" }
    & $Python @Arguments
    exit $LASTEXITCODE
}
finally {
    Pop-Location
}
