# Contributing

## Local setup

```bash
uv venv
source .venv/bin/activate
uv pip install -r requirements.txt
python -m unittest discover -s tests -q
```

Use Python 3.12 or newer. Keep changes focused and prefer the existing standard-library-heavy style unless a dependency is clearly justified.

## Development rules

- Do not commit `.env`, tokens, private keys, local saves, build output, release artifacts, caches, or virtual environments.
- Keep gameplay balance changes grounded in `economy_config.json`, `economy.py`, and the related contract tests.
- Add or update tests when changing progression, saves, leaderboard sync, updater behavior, dimensions, achievements, or release tooling.
- Keep generated files out of commits unless they are intentional source assets.
- Confirm redistribution rights before adding images, music, sounds, fonts, or branded content.

## Useful commands

```bash
python -m unittest discover -s tests -q
python build_exe.py --dry-run
python scripts/validate_update_manifest.py artifacts/update_manifest.json
```

The manifest validator command expects a generated artifact and is mainly useful during release packaging.
