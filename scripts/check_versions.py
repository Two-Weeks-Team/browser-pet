#!/usr/bin/env python3
"""Fail when the version differs across the native packages, extension manifest, Info.plist and CHANGELOG.

See docs/VERSIONING.md ("One version everywhere").
"""

from __future__ import annotations

import argparse
import json
import plistlib
import re
import sys
import tomllib
from pathlib import Path

HEADING = re.compile(r"^##\s+\[?(?P<v>[^\]\s]+)\]?", re.MULTILINE)


def changelog_version(path: Path) -> str | None:
    """Most recent release heading, or None when there is no file or only Unreleased."""
    if not path.exists():
        return None
    for m in HEADING.finditer(path.read_text(encoding="utf-8")):
        if m.group("v").lower() != "unreleased":
            return m.group("v")
    return None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    root = parser.parse_args(argv).root
    manifest = json.loads((root / "extension/manifest.json").read_text(encoding="utf-8"))
    found = {
        "extension/manifest.json": manifest.get("version_name", manifest["version"]),
        "app/Info.plist": plistlib.loads((root / "app/Info.plist").read_bytes())["CFBundleShortVersionString"],
    }
    for member in ("core", "reading-rules", "relay"):
        package = f"native/{member}/Cargo.toml"
        found[package] = tomllib.loads((root / package).read_text(encoding="utf-8"))["package"]["version"]
    released = changelog_version(root / "CHANGELOG.md")
    if released is not None:
        found["CHANGELOG.md"] = released
    for where, v in found.items():
        print(f"{where}: {v}")
    if len(set(found.values())) != 1:
        print("versions disagree", file=sys.stderr)
        return 1
    if released is None:
        print("CHANGELOG.md: no release heading yet (Unreleased only or no file), skipped")
    return 0


if __name__ == "__main__":
    sys.exit(main())
