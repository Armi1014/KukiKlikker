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

$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest

function Invoke-CheckedCommand {
  param(
    [Parameter(Mandatory=$true)][string]$FilePath,
    [Parameter(Mandatory=$true)][string[]]$Arguments
  )

  if ($FilePath -ieq "gh") {
    $output = (& $FilePath @Arguments 2>&1)
    if ($null -ne $output) {
      $output | ForEach-Object { Write-Host $_ }
    }
    $exitCode = [int]$LASTEXITCODE
    if ($exitCode -eq 0) {
      return
    }

    $tokenEnvName = Get-EnvTokenName
    $outputText = ""
    if ($null -ne $output) {
      $outputText = (($output | ForEach-Object { [string]$_ }) -join "`n")
    }
    $shouldRetryWithoutEnvToken = (
      (-not [string]::IsNullOrWhiteSpace($tokenEnvName)) -and
      ($outputText -match "Resource not accessible by personal access token")
    )

    if ($shouldRetryWithoutEnvToken) {
      Write-Host "[release] gh command failed with PAT permissions; retrying once using stored gh auth login..."
      Remove-Item Env:GH_TOKEN -ErrorAction SilentlyContinue
      Remove-Item Env:GITHUB_TOKEN -ErrorAction SilentlyContinue

      $retryOutput = (& $FilePath @Arguments 2>&1)
      if ($null -ne $retryOutput) {
        $retryOutput | ForEach-Object { Write-Host $_ }
      }
      $retryExit = [int]$LASTEXITCODE
      if ($retryExit -eq 0) {
        return
      }
      throw "Command failed after token fallback (exit $retryExit): $FilePath $($Arguments -join ' ')"
    }

    throw "Command failed (exit $exitCode): $FilePath $($Arguments -join ' ')"
  }

  & $FilePath @Arguments
  if ($LASTEXITCODE -ne 0) {
    throw "Command failed (exit $LASTEXITCODE): $FilePath $($Arguments -join ' ')"
  }
}

function Write-Utf8NoBomFile {
  param(
    [Parameter(Mandatory=$true)][string]$Path,
    [Parameter(Mandatory=$true)][string]$Content
  )
  $encoding = New-Object System.Text.UTF8Encoding($false)
  [System.IO.File]::WriteAllText($Path, $Content, $encoding)
}

function Normalize-VersionNumber {
  param(
    [Parameter(Mandatory=$true)][string]$RawVersion
  )
  $clean = ($RawVersion.Trim()).TrimStart("v", "V")
  if (-not $clean) {
    throw "Version cannot be empty. Use values like v1.6.0."
  }
  return $clean
}

function Resolve-PythonCommand {
  param(
    [Parameter(Mandatory=$true)][string]$ProjectRoot
  )

  if ($PythonExe) {
    return @{
      FilePath = $PythonExe
      Arguments = @()
    }
  }

  $venvPython = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
  if (Test-Path $venvPython) {
    return @{
      FilePath = $venvPython
      Arguments = @()
    }
  }

  if (Get-Command python -ErrorAction SilentlyContinue) {
    return @{
      FilePath = "python"
      Arguments = @()
    }
  }
  if (Get-Command python3 -ErrorAction SilentlyContinue) {
    return @{
      FilePath = "python3"
      Arguments = @()
    }
  }
  if (Get-Command py -ErrorAction SilentlyContinue) {
    return @{
      FilePath = "py"
      Arguments = @("-3")
    }
  }

  throw "Python was not found (set -PythonExe, use .venv\Scripts\python.exe, or install py/python/python3)."
}

function Resolve-GitHubRepoArg {
  param(
    [Parameter(Mandatory=$true)][string]$RepoArg
  )

  $trimmed = $RepoArg.Trim()
  if (-not $trimmed) {
    throw "Release repo is empty. Pass -Repo OWNER/REPO or set KUKIKLIKKER_RELEASE_REPO."
  }

  if ($trimmed -match "^[^/\s]+/[^/\s]+$") {
    return $trimmed
  }
  if ($trimmed -match "^[^/\s]+/[^/\s]+/[^/\s]+$") {
    return $trimmed
  }

  if ($trimmed -match "^[^/\s]+$") {
    if (-not (Get-Command gh -ErrorAction SilentlyContinue)) {
      throw "Repo '$trimmed' has no owner. Install gh or pass OWNER/REPO explicitly."
    }
    $owner = (& gh api user --jq ".login" 2>$null)
    if ($LASTEXITCODE -ne 0 -or -not $owner) {
      throw "Repo '$trimmed' has no owner. Pass OWNER/REPO explicitly or run gh auth login first."
    }
    return "$($owner.Trim())/$trimmed"
  }

  throw "Invalid repo format '$trimmed'. Expected OWNER/REPO (or REPO to auto-use your gh account)."
}

function Get-EnvTokenName {
  if (-not [string]::IsNullOrWhiteSpace([string]$env:GH_TOKEN)) {
    return "GH_TOKEN"
  }
  if (-not [string]::IsNullOrWhiteSpace([string]$env:GITHUB_TOKEN)) {
    return "GITHUB_TOKEN"
  }
  return ""
}

function Resolve-GhAuthForReleaseRepo {
  param(
    [Parameter(Mandatory=$true)][string]$RepoForGh
  )

  $tokenEnvName = Get-EnvTokenName
  if (-not $tokenEnvName) {
    return
  }

  Write-Host "[release] Auth note: gh will use token from $tokenEnvName environment variable (overrides stored gh login)."

  & gh api "repos/$RepoForGh/releases?per_page=1" *> $null
  if ($LASTEXITCODE -eq 0) {
    return
  }

  Write-Host "[release] $tokenEnvName cannot access release endpoints for $RepoForGh; trying stored gh auth login..."

  $hadGhToken = Test-Path Env:GH_TOKEN
  $hadGithubToken = Test-Path Env:GITHUB_TOKEN
  $savedGhToken = [string]$env:GH_TOKEN
  $savedGithubToken = [string]$env:GITHUB_TOKEN

  Remove-Item Env:GH_TOKEN -ErrorAction SilentlyContinue
  Remove-Item Env:GITHUB_TOKEN -ErrorAction SilentlyContinue

  & gh auth status --hostname github.com *> $null
  if ($LASTEXITCODE -eq 0) {
    & gh api "repos/$RepoForGh/releases?per_page=1" *> $null
    if ($LASTEXITCODE -eq 0) {
      Write-Host "[release] Using stored gh auth login for release upload."
      return
    }
  }

  if ($hadGhToken) {
    $env:GH_TOKEN = $savedGhToken
  }
  else {
    Remove-Item Env:GH_TOKEN -ErrorAction SilentlyContinue
  }
  if ($hadGithubToken) {
    $env:GITHUB_TOKEN = $savedGithubToken
  }
  else {
    Remove-Item Env:GITHUB_TOKEN -ErrorAction SilentlyContinue
  }

  throw (
    "Current gh auth cannot access releases for '$RepoForGh'. " +
    "If using a PAT, ensure it has repository write access (classic PAT: repo/public_repo; " +
    "fine-grained PAT: Workflows=Read and write, Contents=Read and write) and repo access."
  )
}

function Assert-GhReleaseWriteAccess {
  param(
    [Parameter(Mandatory=$true)][string]$RepoForGh
  )

  & gh api "repos/$RepoForGh/releases?per_page=1" *> $null
  if ($LASTEXITCODE -ne 0) {
    throw (
      "Current gh auth cannot read release endpoints for '$RepoForGh'. " +
      "Verify token/repo permissions (or clear GH_TOKEN/GITHUB_TOKEN to use 'gh auth login')."
    )
  }

  $pushPermissionRaw = (& gh api "repos/$RepoForGh" --jq ".permissions.push" 2>$null)
  if ($LASTEXITCODE -ne 0) {
    throw (
      "Could not verify write permissions for '$RepoForGh' with current gh auth. " +
      "Run 'gh auth status -h github.com' and ensure your token can access this repo."
    )
  }

  $pushPermission = ([string]$pushPermissionRaw).Trim().ToLowerInvariant()
  if ($pushPermission -ne "true") {
    throw (
      "Current gh auth does not have write access to '$RepoForGh', so release creation/upload will fail." +
      " Use a token with repository write access (classic PAT: repo/public_repo scope; fine-grained PAT: repository access with Workflows=Read and write and Contents=Read and write), or clear GH_TOKEN/GITHUB_TOKEN and run 'gh auth login'."
    )
  }
}

function Get-ReleaseNotesText {
  param(
    [Parameter(Mandatory=$true)][AllowEmptyString()][string]$ExplicitNotes,
    [Parameter(Mandatory=$true)][string]$ProjectRoot,
    [Parameter(Mandatory=$true)][string]$RelativeChangelogPath,
    [Parameter(Mandatory=$true)][string]$VersionNumber,
    [Parameter(Mandatory=$true)][string]$VersionTag
  )

  $notes = $ExplicitNotes.Trim()
  if ($notes) {
    return $notes
  }

  $fullPath = Join-Path $ProjectRoot $RelativeChangelogPath
  if (-not (Test-Path $fullPath)) {
    return "Release $VersionTag"
  }

  try {
    $content = Get-Content -Raw -Path $fullPath -Encoding UTF8
  }
  catch {
    return "Release $VersionTag"
  }

  $escaped = [regex]::Escape($VersionNumber)
  $pattern = "(?ms)^##\s+v?$escaped\s*(?:\r?\n)(.*?)(?=^##\s+|\z)"
  $match = [regex]::Match($content, $pattern)
  if (-not $match.Success) {
    return "Release $VersionTag"
  }

  $section = $match.Groups[1].Value.Trim()
  if (-not $section) {
    return "Release $VersionTag"
  }
  return $section
}

function Write-Sha256File {
  param(
    [Parameter(Mandatory=$true)][string]$AssetPath,
    [Parameter(Mandatory=$true)][string]$OutputPath,
    [Parameter(Mandatory=$true)][string]$Label
  )
  $hash = (Get-FileHash -Path $AssetPath -Algorithm SHA256).Hash.ToLowerInvariant()
  $line = "$hash  $Label`n"
  Write-Utf8NoBomFile -Path $OutputPath -Content $line
  return $hash
}

function Assert-ReleaseArtifacts {
  param(
    [Parameter(Mandatory=$true)][string]$ExeAssetPath,
    [Parameter(Mandatory=$true)][string]$ZipAssetPath,
    [Parameter(Mandatory=$true)][string]$ManifestPath,
    [Parameter(Mandatory=$true)][string]$ExpectedVersion,
    [Parameter(Mandatory=$true)][string]$ExpectedExeUrl,
    [Parameter(Mandatory=$true)][string]$ExpectedExeSha
  )

  foreach ($path in @($ExeAssetPath, $ZipAssetPath, $ManifestPath)) {
    if (-not (Test-Path $path)) {
      throw "Smoke check failed: missing asset $path"
    }
  }

  $zipSize = [int64](Get-Item -Path $ZipAssetPath).Length
  if ($zipSize -le 0) {
    throw "Smoke check failed: ZIP asset is empty."
  }

  $exeHash = (Get-FileHash -Path $ExeAssetPath -Algorithm SHA256).Hash.ToLowerInvariant()
  if ($exeHash -ne $ExpectedExeSha) {
    throw "Smoke check failed: EXE checksum mismatch."
  }

  try {
    $manifest = Get-Content -Raw -Path $ManifestPath -Encoding UTF8 | ConvertFrom-Json
  }
  catch {
    throw "Smoke check failed: manifest is not valid JSON."
  }

  $manifestKeys = @($manifest.PSObject.Properties.Name)
  foreach ($requiredKey in @("version", "exe_url", "sha256", "size_bytes")) {
    if ($manifestKeys -notcontains $requiredKey) {
      throw "Smoke check failed: manifest is missing '$requiredKey'."
    }
  }

  $manifestVersion = [string]$manifest.version
  $manifestUrl = [string]$manifest.exe_url
  $manifestSha = ([string]$manifest.sha256).ToLowerInvariant()
  $manifestSizeRaw = $manifest.size_bytes

  if (-not $manifestVersion.Trim()) {
    throw "Smoke check failed: manifest.version is empty."
  }
  if (-not $manifestUrl.Trim()) {
    throw "Smoke check failed: manifest.exe_url is empty."
  }
  if (-not $manifestUrl.ToLowerInvariant().StartsWith("https://")) {
    throw "Smoke check failed: manifest.exe_url must use HTTPS."
  }
  if ($manifestSha -notmatch "^[0-9a-f]{64}$") {
    throw "Smoke check failed: manifest.sha256 must be 64 hex characters."
  }
  try {
    $manifestSize = [int64]$manifestSizeRaw
  }
  catch {
    throw "Smoke check failed: manifest.size_bytes must be an integer."
  }
  if ($manifestSize -le 0) {
    throw "Smoke check failed: manifest.size_bytes must be greater than 0."
  }

  if ($manifestVersion -ne $ExpectedVersion) {
    throw "Smoke check failed: manifest.version '$manifestVersion' does not match '$ExpectedVersion'."
  }
  if ($manifestUrl -ne $ExpectedExeUrl) {
    throw "Smoke check failed: manifest.exe_url '$manifestUrl' does not match expected URL."
  }
  if ($manifestSha -ne $ExpectedExeSha) {
    throw "Smoke check failed: manifest.sha256 does not match EXE checksum."
  }
}

$scriptDir = Split-Path -Parent $PSCommandPath
$projectRoot = Split-Path -Parent $scriptDir

Push-Location $projectRoot
try {
  $versionNumber = Normalize-VersionNumber -RawVersion $Version
  $versionTag = "v$versionNumber"

  $minVersionNumber = ""
  if ($MinVersion.Trim()) {
    $minVersionNumber = Normalize-VersionNumber -RawVersion $MinVersion
  }

  if (-not $Repo.Trim()) {
    $Repo = [string]$env:KUKIKLIKKER_RELEASE_REPO
  }
  if (-not $Repo.Trim()) {
    $Repo = [string]$env:COOKIE_RELEASE_REPO
  }
  if (-not $Repo.Trim()) {
    throw "Release repo is required. Pass -Repo OWNER/REPO or set KUKIKLIKKER_RELEASE_REPO."
  }
  $repoForGh = Resolve-GitHubRepoArg -RepoArg $Repo

  if (-not $AllowVersionMismatch) {
    $buildInfoPath = Join-Path $projectRoot "build_info.json"
    if (-not (Test-Path $buildInfoPath)) {
      throw "build_info.json is missing; cannot verify app version for updater compatibility."
    }
    try {
      $buildInfo = Get-Content -Raw -Path $buildInfoPath -Encoding UTF8 | ConvertFrom-Json
      $buildInfoVersion = Normalize-VersionNumber -RawVersion ([string]$buildInfo.version)
    }
    catch {
      throw "Could not parse build_info.json to validate version."
    }
    if ($buildInfoVersion -ne $versionNumber) {
      throw "Version mismatch: build_info.json has '$buildInfoVersion' but release version is '$versionNumber'. Update build_info.json or pass -AllowVersionMismatch."
    }
  }

  $pythonCmd = $null
  if ((-not $SkipTests) -or (-not $SkipBuild)) {
    $pythonCmd = Resolve-PythonCommand -ProjectRoot $projectRoot
  }

  if (-not $SkipTests) {
    Write-Host "[release] Running tests..."
    Invoke-CheckedCommand -FilePath $pythonCmd.FilePath -Arguments ($pythonCmd.Arguments + @("-m", "unittest", "discover", "-s", "tests", "-q"))
  }

  if (-not $SkipBuild) {
    Write-Host "[release] Building executable..."
    $buildArgs = @("build_exe.py")
    if ($BuildSkipDeps) {
      $buildArgs += "--skip-deps"
    }
    if ($BuildNoClean) {
      $buildArgs += "--no-clean"
    }
    Invoke-CheckedCommand -FilePath $pythonCmd.FilePath -Arguments ($pythonCmd.Arguments + $buildArgs)
  }

  $distExe = Join-Path $projectRoot "dist\KukiKlikker.exe"
  if (-not (Test-Path $distExe)) {
    throw "Build output not found: $distExe"
  }
  if ($SkipBuild) {
    $buildInfoPath = Join-Path $projectRoot "build_info.json"
    if (Test-Path $buildInfoPath) {
      $distStamp = (Get-Item -Path $distExe).LastWriteTimeUtc
      $buildInfoStamp = (Get-Item -Path $buildInfoPath).LastWriteTimeUtc
      if ($distStamp -lt $buildInfoStamp) {
        throw (
          "SkipBuild safety check failed: dist\\KukiKlikker.exe is older than build_info.json. " +
          "Rebuild first (without -SkipBuild) so the uploaded EXE matches the release version."
        )
      }
    }
  }

  $artifactsDir = Join-Path $projectRoot "artifacts"
  $exeName = "KukiKlikker.exe"
  $zipName = "KukiKlikker-$versionTag-win-x64.zip"
  $manifestName = "update_manifest.json"

  $exeAsset = Join-Path $artifactsDir $exeName
  $zipAsset = Join-Path $artifactsDir $zipName
  $exeShaAsset = Join-Path $artifactsDir "$exeName.sha256"
  $zipShaAsset = Join-Path $artifactsDir "$zipName.sha256"
  $manifestAsset = Join-Path $artifactsDir $manifestName

  New-Item -ItemType Directory -Force -Path $artifactsDir | Out-Null
  Copy-Item -Path $distExe -Destination $exeAsset -Force
  if (Test-Path $zipAsset) {
    Remove-Item -Path $zipAsset -Force
  }
  Compress-Archive -Path $exeAsset -DestinationPath $zipAsset -Force

  $exeSha = Write-Sha256File -AssetPath $exeAsset -OutputPath $exeShaAsset -Label $exeName
  $zipSha = Write-Sha256File -AssetPath $zipAsset -OutputPath $zipShaAsset -Label $zipName
  $exeSize = [int64](Get-Item -Path $exeAsset).Length

  $releasePageUrl = "https://github.com/$repoForGh/releases/tag/$versionTag"
  $exeDownloadUrl = "https://github.com/$repoForGh/releases/download/$versionTag/$exeName"
  $zipDownloadUrl = "https://github.com/$repoForGh/releases/download/$versionTag/$zipName"
  $manifestLatestUrl = "https://github.com/$repoForGh/releases/latest/download/$manifestName"
  $manifestTaggedUrl = "https://github.com/$repoForGh/releases/download/$versionTag/$manifestName"

  $manifestPayload = [ordered]@{
    version = $versionNumber
    exe_url = $exeDownloadUrl
    sha256 = $exeSha
    size_bytes = $exeSize
    min_version = $minVersionNumber
    notes_url = $releasePageUrl
    release_page = $releasePageUrl
  }
  $manifestJson = ($manifestPayload | ConvertTo-Json -Depth 4)
  Write-Utf8NoBomFile -Path $manifestAsset -Content ($manifestJson + "`n")

  Assert-ReleaseArtifacts `
    -ExeAssetPath $exeAsset `
    -ZipAssetPath $zipAsset `
    -ManifestPath $manifestAsset `
    -ExpectedVersion $versionNumber `
    -ExpectedExeUrl $exeDownloadUrl `
    -ExpectedExeSha $exeSha

  $releaseNotes = Get-ReleaseNotesText `
    -ExplicitNotes $Notes `
    -ProjectRoot $projectRoot `
    -RelativeChangelogPath $ChangelogPath `
    -VersionNumber $versionNumber `
    -VersionTag $versionTag

  $releaseUrl = $releasePageUrl
  $assetPaths = @($exeAsset, $exeShaAsset, $zipAsset, $zipShaAsset, $manifestAsset)

  if (-not $SkipUpload) {
    if (-not (Get-Command gh -ErrorAction SilentlyContinue)) {
      throw "GitHub CLI (gh) is not installed. Install it from https://cli.github.com/ and run 'gh auth login'."
    }

    Resolve-GhAuthForReleaseRepo -RepoForGh $repoForGh

    & gh auth status --hostname github.com *> $null
    if ($LASTEXITCODE -ne 0) {
      throw "gh is not authenticated. Run 'gh auth login' first."
    }
    Assert-GhReleaseWriteAccess -RepoForGh $repoForGh

    & gh release view $versionTag --repo $repoForGh *> $null
    $releaseExists = ($LASTEXITCODE -eq 0)

    if ($releaseExists) {
      Write-Host "[release] Release $versionTag exists; uploading assets with --clobber..."
      Invoke-CheckedCommand -FilePath "gh" -Arguments (@("release", "upload", $versionTag) + $assetPaths + @("--repo", $repoForGh, "--clobber"))
      Invoke-CheckedCommand -FilePath "gh" -Arguments @("release", "edit", $versionTag, "--repo", $repoForGh, "--title", "Kuki Klikker $versionTag", "--notes", $releaseNotes)
    }
    else {
      $createArgs = @("release", "create", $versionTag) + $assetPaths + @("--repo", $repoForGh, "--title", "Kuki Klikker $versionTag", "--notes", $releaseNotes)
      if ($Draft) {
        $createArgs += "--draft"
      }
      if ($Prerelease) {
        $createArgs += "--prerelease"
      }
      Invoke-CheckedCommand -FilePath "gh" -Arguments $createArgs
    }

    $viewUrl = (& gh release view $versionTag --repo $repoForGh --json url --jq ".url" 2>$null)
    if ($LASTEXITCODE -eq 0 -and $viewUrl) {
      $releaseUrl = [string]$viewUrl
      $releaseUrl = $releaseUrl.Trim()
    }
  }

  Write-Host ""
  Write-Host "[release] Completed successfully."
  Write-Host "Release URL: $releaseUrl"
  Write-Host "Updater manifest URL (latest): $manifestLatestUrl"
  Write-Host "Updater manifest URL (tagged): $manifestTaggedUrl"
  Write-Host "Updater EXE URL: $exeDownloadUrl"
  Write-Host "ZIP URL: $zipDownloadUrl"
  Write-Host "Version: $versionTag"
  Write-Host "EXE SHA256: $exeSha"
  Write-Host "ZIP SHA256: $zipSha"
  Write-Host "Updater env vars:"
  Write-Host "  COOKIE_UPDATE_ENABLED=1"
  Write-Host "  COOKIE_UPDATE_MANIFEST_URL=$manifestLatestUrl"
  Write-Host "  COOKIE_UPDATE_RELEASES_URL=https://github.com/$repoForGh/releases"
  Write-Host "Local artifacts:"
  Write-Host "  $exeAsset"
  Write-Host "  $exeShaAsset"
  Write-Host "  $zipAsset"
  Write-Host "  $zipShaAsset"
  Write-Host "  $manifestAsset"
}
finally {
  Pop-Location
}
