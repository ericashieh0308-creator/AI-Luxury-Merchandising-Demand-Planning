param(
    [string]$Config,
    [string]$FashionConfig,
    [string]$Output,
    [string]$Downloads,
    [string]$Csv,
    [string]$Parquet,
    [string]$Sales,
    [string]$Inventory,
    [string]$Cosmetics,
    [string]$Catalog,
    [string[]]$Search,
    [ValidateSet("csv", "parquet")][string]$Prefer = "csv",
    [ValidateSet("core", "all", "beauty", "catalog")][string]$Mode = "core",
    [switch]$CsvOnly,
    [switch]$DryRun,
    [switch]$Fixture
)
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
if (-not $Downloads) {
    $Folders = Get-ItemProperty -Path 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders' -ErrorAction SilentlyContinue
    $DownloadFolder = $Folders.'{374DE290-123F-4565-9164-39C4925E467B}'
    if ($DownloadFolder) {
        $Downloads = [Environment]::ExpandEnvironmentVariables($DownloadFolder)
    }
}
$Arguments = @("-m", "scripts.ingest_phase22", "--prefer", $Prefer, "--mode", $Mode, "--install-parquet")
$Options = [ordered]@{
    "config" = $Config; "fashion-config" = $FashionConfig; "output" = $Output
    "downloads" = $Downloads; "csv" = $Csv; "parquet" = $Parquet; "sales" = $Sales
    "inventory" = $Inventory; "cosmetics" = $Cosmetics; "catalog" = $Catalog
}
foreach ($Option in $Options.GetEnumerator()) {
    if ($Option.Value) {
        $Path = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Option.Value)
        $Arguments += @("--$($Option.Key)", $Path)
    }
}
foreach ($Directory in $Search) {
    $Arguments += @("--search", $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Directory))
}
if ($CsvOnly) { $Arguments += "--csv-only" }
if ($DryRun) { $Arguments += "--dry-run" }
if ($Fixture) { $Arguments += "--fixture" }
Push-Location $Root
try {
    $Python = Join-Path $Root ".venv\Scripts\python.exe"
    if (-not (Test-Path $Python)) {
        & py -3.12 -m venv .venv
        if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    }
    & $Python @Arguments
    exit $LASTEXITCODE
}
finally {
    Pop-Location
}
