#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PS_SCRIPT="$SCRIPT_DIR/release.ps1"

if [[ ! -f "$PS_SCRIPT" ]]; then
  echo "Missing PowerShell release script: $PS_SCRIPT" >&2
  exit 1
fi

if [[ -x "/mnt/c/Program Files/PowerShell/7/pwsh.exe" ]]; then
  PS_BIN="/mnt/c/Program Files/PowerShell/7/pwsh.exe"
elif [[ -x "/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe" ]]; then
  PS_BIN="/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe"
else
  echo "Could not find Windows PowerShell executable from WSL." >&2
  echo "Install PowerShell 7 on Windows or ensure powershell.exe is available." >&2
  exit 1
fi

PS_SCRIPT_WIN="$(wslpath -w "$PS_SCRIPT")"
"$PS_BIN" -NoProfile -ExecutionPolicy Bypass -File "$PS_SCRIPT_WIN" "$@"
