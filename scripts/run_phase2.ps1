param(
    [string]$Config,
    [string]$Fashion,
    [string]$Cosmetics,
    [string]$Output,
    [switch]$Fixture
)
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
foreach ($Name in @("Config", "Fashion", "Cosmetics", "Output")) {
    $Value = Get-Variable -Name $Name -ValueOnly
    if ($Value) {
        Set-Variable -Name $Name -Value $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Value)
    }
}
Push-Location $Root
try {
    $Python = Join-Path $Root ".venv\Scripts\python.exe"
    if (-not (Test-Path $Python)) {
        & py -3.12 -m venv .venv
        if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    }
    $Arguments = @("-m", "scripts.ingest_phase2")
    if ($Config) { $Arguments += @("--config", $Config) }
    if ($Fashion) { $Arguments += @("--fashion", $Fashion) }
    if ($Cosmetics) { $Arguments += @("--cosmetics", $Cosmetics) }
    if ($Output) { $Arguments += @("--output", $Output) }
    if ($Fixture) { $Arguments += "--fixture" }
    & $Python @Arguments
    exit $LASTEXITCODE
}
finally {
    Pop-Location
}
