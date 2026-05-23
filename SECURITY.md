# Security Policy

## Supported versions

Security fixes should target the current source version in `main` unless a release branch is created.

## Secret handling

Never commit:

- `.env` files or shell history.
- GitHub tokens, PlayFab admin tokens, private keys, certificates, cookies, or passwords.
- Local `savegame.json` files or generated release artifacts.

Use `.env.example` for placeholders only. Local release authentication should use GitHub CLI (`gh auth login`) or temporary shell environment variables.

## Reporting

Open a private report with the maintainer if possible. Include:

- A short description of the issue.
- Affected files, versions, or release artifacts.
- Steps to reproduce without including real secrets.

If you accidentally commit a secret, rotate it immediately before cleaning git history.
