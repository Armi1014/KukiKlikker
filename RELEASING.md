# Releasing (Local Build + GitHub Release Host)

This project uses a local-only release flow:
- Build happens on your own Windows machine.
- Source code is not uploaded by the release script.
- GitHub is only used as a public release-asset host (`.exe`, `.zip`, checksums, `update_manifest.json`).

## One-time setup
1. Create a **public** GitHub repo that will host release assets only.
2. Install GitHub CLI: <https://cli.github.com/>
3. Log in:
   - `gh auth login`
4. If you use PAT auth:
   - Classic PAT: include `repo` (or `public_repo` for public-only workflows).
   - Fine-grained PAT: grant repository access with `Workflows: Read and write` and `Contents: Read and write`.
5. (Optional) Set a default release host repo:
   - PowerShell: `$env:KUKIKLIKKER_RELEASE_REPO = "OWNER/REPO"`
   - Persistent: `setx KUKIKLIKKER_RELEASE_REPO "OWNER/REPO"`

## Before each release
1. Update `build_info.json` version so it matches the release tag (without `v`).
   - Example: tag `v1.6.0` -> `build_info.json` version `1.6.0`
2. Ensure changelog entry exists (optional but recommended):
   - `CHANGELOG.md` section header: `## v1.6.0`
3. (Optional quick gate) Validate the release manifest schema:
   - `python scripts/validate_update_manifest.py artifacts/update_manifest.json`

## Release command (Windows PowerShell)
```powershell
.\scripts\release.ps1 -Version v1.6.0 -Repo OWNER/REPO
```

## Interactive release wizard (Windows)
```bat
release_wizard.bat
```
This prompts for version/repo and common flags, then runs `release.ps1` for you.

## Release command (from WSL)
```bash
./scripts/release.sh -Version v1.6.0 -Repo OWNER/REPO
```

## What the release script does
1. Runs tests: `python -m unittest discover -s tests -q`
2. Builds EXE via existing build system: `build_exe.py`
3. Creates artifacts:
   - `KukiKlikker.exe`
   - `KukiKlikker.exe.sha256`
   - `KukiKlikker-vX.Y.Z-win-x64.zip`
   - `KukiKlikker-vX.Y.Z-win-x64.zip.sha256`
   - `update_manifest.json` (auto-generated for updater)
4. Creates or updates GitHub Release and uploads assets.
5. Prints:
   - Release URL
   - Updater manifest URL(s)
   - Updater EXE URL
   - SHA256 hashes

The release script also performs a manifest safety gate and fails if:
- required keys are missing (`version`, `exe_url`, `sha256`, `size_bytes`)
- `exe_url` is empty or not HTTPS
- `sha256` is not a 64-char hex string
- `size_bytes` is not a positive integer

## Updater contract used by the script
Generated `update_manifest.json` includes:
- `version` (without leading `v`)
- `exe_url` (direct GitHub release asset URL for `KukiKlikker.exe`)
- `sha256` (EXE hash)
- `size_bytes`
- `min_version` (if provided)
- `notes_url`
- `release_page`

The in-app updater expects `update_manifest.json` to be reachable at:
- `https://github.com/OWNER/REPO/releases/latest/download/update_manifest.json`

Updater defaults are built in (no per-PC env setup required):
- `COOKIE_UPDATE_ENABLED` defaults to `1` (enabled)
- `COOKIE_UPDATE_MANIFEST_URL` defaults to `https://github.com/Armi1014/KukiKlikker-Releases/releases/latest/download/update_manifest.json`
- `COOKIE_UPDATE_RELEASES_URL` defaults to `https://github.com/Armi1014/KukiKlikker-Releases/releases`

Environment variables are optional overrides for testing or custom hosts:
- `COOKIE_UPDATE_ENABLED=0|1`
- `COOKIE_UPDATE_MANIFEST_URL=https://github.com/OWNER/REPO/releases/latest/download/update_manifest.json`
- `COOKIE_UPDATE_RELEASES_URL=https://github.com/OWNER/REPO/releases`

## Useful options
- `-Notes "custom release notes"`: override changelog extraction.
- `-Draft`: create as draft release.
- `-Prerelease`: create as prerelease.
- `-SkipTests`: skip unit tests.
- `-SkipBuild`: skip build step (use existing `dist\KukiKlikker.exe`).
- `-SkipUpload`: package and validate artifacts without GitHub upload.
- `-AllowVersionMismatch`: bypass `build_info.json` version guard.
- `-BuildSkipDeps`: pass `--skip-deps` to `build_exe.py`.
- `-BuildNoClean`: pass `--no-clean` to `build_exe.py`.

## Notes
- Keep release host repo public if updater should work without auth.
- The release script does not push source code or tags.
- `gh` prefers `GH_TOKEN` / `GITHUB_TOKEN` environment variables over stored `gh auth login` credentials.
- `release.ps1` now attempts an automatic fallback to stored `gh auth login` when env-token auth cannot access release endpoints.
- `release.ps1` also retries failed `gh` release commands once without env token overrides when GitHub returns `Resource not accessible by personal access token`.
- If release upload returns `403 Resource not accessible by personal access token`:
  - clear env token overrides for the current shell:
    - `Remove-Item Env:GH_TOKEN -ErrorAction SilentlyContinue`
    - `Remove-Item Env:GITHUB_TOKEN -ErrorAction SilentlyContinue`
  - verify active auth:
    - `gh auth status -h github.com`
  - then retry release.
