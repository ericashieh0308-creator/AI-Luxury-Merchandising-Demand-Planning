param([switch]$FixtureOnly, [string]$Question)
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Push-Location $Root
try {
    $Python = Join-Path $Root ".venv\Scripts\python.exe"
    if (-not (Test-Path $Python)) {
        & py -3.12 -m venv .venv
        if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    }
    $Arguments = @("-m", "scripts.plan_phase45")
    if ($FixtureOnly) { $Arguments += "--fixture-only" }
    if ($Question) { $Arguments += @("--question", $Question) }
    & $Python @Arguments
    exit $LASTEXITCODE
}
finally {
    Pop-Location
}
