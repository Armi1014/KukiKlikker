param(
  [Parameter(Mandatory=$true)][string]$Version,
  [string]$Repo = "",
  [string]$PythonExe = "",
  [string]$Notes = "",
  [string]$MinVersion = "",
  [string]$ChangelogPath = "CHANGELOG.md",
  [switch]$Prerelease,
  [switch]$Draft,
  [switch]$SkipTests,
  [switch]$SkipBuild,
  [switch]$SkipUpload,
  [switch]$AllowVersionMismatch,
  [switch]$BuildSkipDeps,
  [switch]$BuildNoClean
)

$target = Join-Path $PSScriptRoot "scripts\release.ps1"
if (-not (Test-Path $target)) {
  throw "Missing release script: $target"
}

& $target @PSBoundParameters
exit $LASTEXITCODE
