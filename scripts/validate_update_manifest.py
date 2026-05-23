#!/usr/bin/env python3
"""Validate updater manifest schema and optional expected values.

Usage:
  python scripts/validate_update_manifest.py artifacts/update_manifest.json
  python scripts/validate_update_manifest.py artifacts/update_manifest.json \
    --expected-version 1.5.6 \
    --expected-exe-url https://github.com/OWNER/REPO/releases/download/v1.5.6/KukiKlikker.exe \
    --expected-sha256 <64-hex> \
    --expected-size-bytes 104399221
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path


def _normalize_version(value: object) -> str:
    return str(value or "").strip().lstrip("vV")


def _normalize_sha256(value: object) -> str:
    return str(value or "").strip().lower()


def _is_hex_64(value: str) -> bool:
    return len(value) == 64 and all(ch in "0123456789abcdef" for ch in value)


def validate_manifest_payload(payload: object) -> dict[str, object]:
    if not isinstance(payload, dict):
        raise ValueError("Manifest root must be a JSON object.")

    version = _normalize_version(payload.get("version"))
    if not version:
        raise ValueError("Manifest is missing a non-empty 'version'.")

    exe_url = str(payload.get("exe_url", "") or "").strip()
    if not exe_url:
        raise ValueError("Manifest is missing a non-empty 'exe_url'.")
    if not exe_url.lower().startswith("https://"):
        raise ValueError("Manifest 'exe_url' must use HTTPS.")

    sha256 = _normalize_sha256(payload.get("sha256"))
    if not _is_hex_64(sha256):
        raise ValueError("Manifest 'sha256' must be a 64-character hex string.")

    if "size_bytes" not in payload:
        raise ValueError("Manifest is missing required field 'size_bytes'.")
    try:
        size_bytes = int(payload.get("size_bytes", 0))
    except Exception as exc:
        raise ValueError(f"Manifest 'size_bytes' must be an integer: {exc}") from exc
    if size_bytes <= 0:
        raise ValueError("Manifest 'size_bytes' must be greater than 0.")

    return {
        "version": version,
        "exe_url": exe_url,
        "sha256": sha256,
        "size_bytes": size_bytes,
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Validate update_manifest.json for release safety.")
    parser.add_argument("manifest_path", help="Path to update_manifest.json")
    parser.add_argument("--expected-version", default="", help="Expected version (v-prefix optional)")
    parser.add_argument("--expected-exe-url", default="", help="Expected direct EXE download URL")
    parser.add_argument("--expected-sha256", default="", help="Expected EXE SHA256 (64 hex)")
    parser.add_argument("--expected-size-bytes", type=int, default=0, help="Expected EXE size in bytes")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    manifest_path = Path(args.manifest_path)
    if not manifest_path.exists():
        print(f"[manifest-check] ERROR: File not found: {manifest_path}")
        return 2

    try:
        with manifest_path.open("r", encoding="utf-8-sig") as handle:
            payload = json.load(handle)
        normalized = validate_manifest_payload(payload)
    except Exception as exc:
        print(f"[manifest-check] ERROR: {exc}")
        return 1

    expected_version = _normalize_version(args.expected_version)
    if expected_version and normalized["version"] != expected_version:
        print(
            "[manifest-check] ERROR: "
            f"version mismatch (expected '{expected_version}', got '{normalized['version']}')"
        )
        return 1

    expected_exe_url = str(args.expected_exe_url or "").strip()
    if expected_exe_url and normalized["exe_url"] != expected_exe_url:
        print(
            "[manifest-check] ERROR: "
            f"exe_url mismatch (expected '{expected_exe_url}', got '{normalized['exe_url']}')"
        )
        return 1

    expected_sha256 = _normalize_sha256(args.expected_sha256)
    if expected_sha256:
        if not _is_hex_64(expected_sha256):
            print("[manifest-check] ERROR: expected-sha256 must be a 64-character hex string.")
            return 2
        if normalized["sha256"] != expected_sha256:
            print(
                "[manifest-check] ERROR: "
                f"sha256 mismatch (expected '{expected_sha256}', got '{normalized['sha256']}')"
            )
            return 1

    if args.expected_size_bytes > 0 and int(normalized["size_bytes"]) != int(args.expected_size_bytes):
        print(
            "[manifest-check] ERROR: "
            f"size_bytes mismatch (expected '{args.expected_size_bytes}', got '{normalized['size_bytes']}')"
        )
        return 1

    print(
        "[manifest-check] OK: "
        f"version={normalized['version']} "
        f"size_bytes={normalized['size_bytes']} "
        f"exe_url={normalized['exe_url']} "
        f"sha256={normalized['sha256']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
