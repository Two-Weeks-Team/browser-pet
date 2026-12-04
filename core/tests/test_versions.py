import json
import plistlib
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "check_versions.py"
VERSION = json.loads((ROOT / "extension" / "manifest.json").read_text())["version"]


def run_check(root: Path) -> int:
    return subprocess.run([sys.executable, str(SCRIPT), "--root", str(root)], capture_output=True).returncode


@pytest.fixture
def tmp_repo(tmp_path):
    for rel in (
        "native/core/Cargo.toml", "native/reading-rules/Cargo.toml", "native/relay/Cargo.toml",
        "extension/manifest.json", "app/Info.plist",
    ):
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(ROOT / rel, tmp_path / rel)
    return tmp_path


def test_versions_agree():
    assert subprocess.run([sys.executable, str(SCRIPT)], cwd=ROOT).returncode == 0


def test_versions_mismatch_detected(tmp_repo):
    m = json.loads((tmp_repo / "extension/manifest.json").read_text())
    m["version"] = "99.0.0"
    (tmp_repo / "extension/manifest.json").write_text(json.dumps(m))
    assert run_check(tmp_repo) == 1


def test_plist_mismatch_detected(tmp_repo):
    p = tmp_repo / "app/Info.plist"
    values = plistlib.loads(p.read_bytes())
    values["CFBundleShortVersionString"] = "99.0.0"
    p.write_bytes(plistlib.dumps(values))
    assert run_check(tmp_repo) == 1


def test_changelog_release_heading_checked(tmp_repo):
    (tmp_repo / "CHANGELOG.md").write_text("# Changelog\n\n## Unreleased\n\n## 0.0.9 - 2026-01-01\n")
    assert run_check(tmp_repo) == 1
    (tmp_repo / "CHANGELOG.md").write_text(f"# Changelog\n\n## Unreleased\n\n## [{VERSION}] - 2026-12-03\n")
    assert run_check(tmp_repo) == 0


def test_changelog_unreleased_only_or_missing_is_skipped(tmp_repo):
    assert run_check(tmp_repo) == 0
    (tmp_repo / "CHANGELOG.md").write_text("# Changelog\n\n## Unreleased\n\n### Added\n- x\n")
    assert run_check(tmp_repo) == 0


def test_release_candidate_uses_version_name(tmp_repo):
    m = json.loads((tmp_repo / "extension/manifest.json").read_text())
    m["version_name"] = f"{VERSION}-rc.1"
    (tmp_repo / "extension/manifest.json").write_text(json.dumps(m))
    assert run_check(tmp_repo) == 1
