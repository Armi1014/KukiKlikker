#!/usr/bin/env python3
"""Universal EXE builder for Kuki Klikker.

Usage:
  python build_exe.py

Options:
  --skip-deps   Skip pip install step
  --no-clean    Keep previous build/dist output
  --dry-run     Print commands without running
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys

APP_NAME = "KukiKlikker"
SPEC_NAME = "KukiKlikker.spec"
ENTRYPOINT = "main.py"
REQUIREMENTS_FILE = "requirements.txt"


def run(cmd: list[str], dry_run: bool = False) -> None:
    pretty = " ".join(f'"{part}"' if " " in part else part for part in cmd)
    print(f"[build] {pretty}")
    if dry_run:
        return
    subprocess.run(cmd, check=True)


def clean_outputs(root: Path, dry_run: bool = False) -> None:
    for relative in ("build",):
        path = root / relative
        if path.exists():
            print(f"[build] remove {path}")
            if not dry_run:
                shutil.rmtree(path, ignore_errors=True)

    dist = root / "dist"
    if not dist.exists():
        return

    for candidate in (
        dist / APP_NAME,
        dist / f"{APP_NAME}.exe",
        dist / f"{APP_NAME}.app",
    ):
        if candidate.exists():
            print(f"[build] remove {candidate}")
            if dry_run:
                continue
            if candidate.is_dir():
                shutil.rmtree(candidate, ignore_errors=True)
            else:
                candidate.unlink(missing_ok=True)


def install_build_dependencies(root: Path, dry_run: bool = False) -> None:
    req = root / REQUIREMENTS_FILE
    run([sys.executable, "-m", "pip", "install", "--upgrade", "pip"], dry_run=dry_run)
    if req.exists():
        run([sys.executable, "-m", "pip", "install", "-r", str(req), "pyinstaller"], dry_run=dry_run)
    else:
        run([sys.executable, "-m", "pip", "install", "pyinstaller"], dry_run=dry_run)


def pyinstaller_fallback_args(root: Path) -> list[str]:
    sep = ";" if os.name == "nt" else ":"
    args = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--windowed",
        "--name",
        APP_NAME,
    ]

    icon = root / "game_icon.ico"
    if icon.exists():
        args.extend(["--icon", str(icon)])

    asset_dirs = ["backgrounds", "skins", "songs", "sounds"]
    for folder in asset_dirs:
        folder_path = root / folder
        if folder_path.exists():
            args.extend(["--add-data", f"{folder_path}{sep}{folder}"])

    data_files = ["economy_config.json", "build_info.json", "CHANGELOG.md"]
    for filename in data_files:
        file_path = root / filename
        if file_path.exists():
            args.extend(["--add-data", f"{file_path}{sep}."])

    args.append(str(root / ENTRYPOINT))
    return args


def build(root: Path, dry_run: bool = False) -> None:
    spec = root / SPEC_NAME
    entry = root / ENTRYPOINT

    if spec.exists():
        run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", str(spec)], dry_run=dry_run)
        return

    if not entry.exists():
        raise FileNotFoundError(f"Could not find {ENTRYPOINT} in {root}")

    run(pyinstaller_fallback_args(root), dry_run=dry_run)


def resolve_output(root: Path) -> Path | None:
    dist = root / "dist"
    candidates = [
        dist / f"{APP_NAME}.exe",
        dist / APP_NAME,
        dist / APP_NAME / f"{APP_NAME}.exe",
    ]
    for candidate in candidates:
        if candidate.exists():
            return candidate
    return None


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build Kuki Klikker executable with PyInstaller.")
    parser.add_argument("--skip-deps", action="store_true", help="Skip pip install/upgrade step.")
    parser.add_argument("--no-clean", action="store_true", help="Do not delete old build/dist outputs.")
    parser.add_argument("--dry-run", action="store_true", help="Print build commands without running them.")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    root = Path(__file__).resolve().parent

    print(f"[build] project root: {root}")
    print(f"[build] python: {sys.executable}")

    try:
        if not args.skip_deps:
            install_build_dependencies(root, dry_run=args.dry_run)

        if not args.no_clean:
            clean_outputs(root, dry_run=args.dry_run)

        build(root, dry_run=args.dry_run)

        if args.dry_run:
            print("[build] dry-run complete")
            return 0

        output = resolve_output(root)
        if output is None:
            print("[build] ERROR: build completed but output executable was not found.")
            return 2

        print(f"[build] SUCCESS: {output}")
        return 0
    except subprocess.CalledProcessError as exc:
        print(f"[build] ERROR: command failed with exit code {exc.returncode}")
        return exc.returncode or 1
    except Exception as exc:
        print(f"[build] ERROR: {exc}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
