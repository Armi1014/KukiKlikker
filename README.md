<div align="center">
  <img src="game_icon.png" alt="Kuki Klikker icon" width="120" />
  <h1>Kuki Klikker</h1>
  <p><strong>A fast, chaotic Python/Tkinter clicker game with prestige, events, cosmetics, music, and optional cloud leaderboards.</strong></p>

  <p>
    <a href="https://github.com/Armi1014/KukiKlikker/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/Armi1014/KukiKlikker/actions/workflows/ci.yml/badge.svg" /></a>
    <img alt="Python 3.12+" src="https://img.shields.io/badge/python-3.12%2B-3776AB?logo=python&logoColor=white" />
    <img alt="Platform" src="https://img.shields.io/badge/platform-Windows%20%7C%20Linux%20%7C%20macOS-0f172a" />
    <a href="LICENSE.md"><img alt="License: MIT" src="https://img.shields.io/badge/license-MIT-green" /></a>
  </p>
</div>

## Screenshot

![Kuki Klikker gameplay screenshot](docs/screenshots/KukiKlikker.png)

## Overview

Kuki Klikker is a desktop idle/clicker game built with Python and Tkinter. The game starts simple, then expands into passive production, upgrades, XP levels, prestige progression, random events, merchant wagers, cosmetics, songs, dimensions, achievements, and optional PlayFab leaderboard/cloud-save sync.

| Area | Details |
| --- | --- |
| App | Python/Tkinter desktop game |
| Entry point | `main.py` |
| Version metadata | `build_info.json` |
| Economy source of truth | `economy_config.json`, `economy.py`, `dimensions.py` |
| Packaging | PyInstaller through `build_exe.py` and `KukiKlikker.spec` |
| Tests | `python -m unittest discover -s tests -q` |

## Features

- Active clicking, passive cookie production, upgrades, milestones, and prestige.
- XP levels, level rewards, critical clicks, timed events, and merchant wagers.
- Unlockable skins, backgrounds, songs, dimension content, and achievements.
- Local save migration into the platform app-data folder.
- Optional PlayFab leaderboard and cloud-save integration.
- Local Windows release automation with checksums and updater manifest generation.

## Quick Start

Requirements:

- Python 3.12 or newer: <https://www.python.org/downloads/>
- uv: <https://docs.astral.sh/uv/>
- Tkinter support in your Python install.

Run from source:

```bash
uv venv
source .venv/bin/activate
uv pip install -r requirements.txt
python main.py
```

Windows PowerShell:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python main.py
```

On Ubuntu/WSL, install Tkinter if your Python does not include it:

```bash
sudo apt update && sudo apt install -y python3-tk
```

## Tests

```bash
python -m unittest discover -s tests -q
```

Headless Tk smoke tests are skipped automatically on Linux when no `DISPLAY` is available.

## Build a Windows EXE

Run this from an activated virtual environment:

```bash
python build_exe.py
```

The script writes generated output to `build/` and `dist/`. Those folders are intentionally ignored by git.

## Release Flow

Release upload is local-only. The scripts build on your machine and use GitHub Releases only as an asset host for the EXE, ZIP, checksums, and `update_manifest.json`.

- Full release guide: `RELEASING.md`
- GitHub CLI: <https://cli.github.com/>
- Windows wizard: `release_wizard.bat`
- WSL wrapper: `scripts/release.sh`

## Save Data

User save data is stored outside the repository:

- Windows: `%LOCALAPPDATA%\KukiKlikker`
- Linux: `${XDG_DATA_HOME:-~/.local/share}/KukiKlikker`
- macOS: `~/Library/Application Support/KukiKlikker`

The legacy root-level `savegame.json` is local player state and is ignored by git.

## Repository Safety

Do not commit real credentials, tokens, private keys, `.env` files, generated release artifacts, or personal save files. This repository includes `.env.example` with placeholder values only.

PlayFab admin actions must use environment variables such as `PLAYFAB_GOAL_ADMIN_TOKEN`; do not hard-code those values. GitHub release credentials should come from `gh auth login`, `GH_TOKEN`, or `GITHUB_TOKEN` in the local shell only.

## Assets and Legal Notes

The game includes image and audio assets under `skins/`, `backgrounds/`, `songs/`, and `sounds/`. Before public redistribution, confirm that every asset is original, properly licensed, or approved for redistribution. See `DISCLAIMER.md` for the project disclaimer and takedown process.

## License

The source code is available under the MIT License. See `LICENSE.md`.

Bundled game assets are documented separately when their source or license is known. Do not reuse assets outside this project unless their redistribution rights are clear.
