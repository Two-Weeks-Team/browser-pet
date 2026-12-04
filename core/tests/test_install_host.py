import fcntl
import json
import os
import subprocess
import sys
import threading
from pathlib import Path

import pytest

from memex_in_browser.install_host import HOST_NAME, install_host, uninstall_host


def test_install_writes_manifest_and_wrapper(tmp_path):
    paths = install_host(extension_id="a" * 32, h=tmp_path / "h", python=Path(sys.executable), browsers=(),
                         extra_dirs=[tmp_path / "nm"])
    m = json.loads((tmp_path / "nm" / "dev.memexinbrowser.relay.json").read_text())
    assert m["allowed_origins"] == ["chrome-extension://" + "a" * 32 + "/"] and m["type"] == "stdio"
    assert os.access(m["path"], os.X_OK) and m["name"] == HOST_NAME == "dev.memexinbrowser.relay"
    assert Path(m["path"]).is_absolute() and m["description"]
    assert tmp_path / "nm" / "dev.memexinbrowser.relay.json" in paths
    uninstall_host(h=tmp_path / "h", browsers=(), extra_dirs=[tmp_path / "nm"])
    assert not (tmp_path / "nm" / "dev.memexinbrowser.relay.json").exists()
    assert not Path(m["path"]).exists()


def test_wrapper_exports_home_and_runs_relay(tmp_path):
    h = tmp_path / "it's home"
    install_host(extension_id="b" * 32, h=h, python=Path(sys.executable), browsers=(), extra_dirs=[tmp_path / "nm"],
                 launch=["false"])
    wrapper = (h / "bin" / "mib-relay").read_text()
    assert wrapper.startswith("#!/bin/sh\n") and "-I -m memex_in_browser.relay" in wrapper
    assert json.loads((h / "relay.json").read_text()) == {
        "launch": ["false"], "manifests": [str(tmp_path / "nm" / f"{HOST_NAME}.json")]}
    # The wrapper really sets MIB_HOME, even with a quote in the path.
    out = subprocess.run(["/bin/sh", "-c", wrapper.replace("exec ", "echo \"$MIB_HOME\" #", 1)],
                         capture_output=True, text=True)
    assert out.stdout.strip() == str(h)


def test_browser_dirs_expand_under_home(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    paths = install_host(extension_id="c" * 32, h=tmp_path / "h", python=Path(sys.executable),
                         browsers=("chrome", "chromium", "chrome-for-testing"))
    assert {p.parent.relative_to(tmp_path).as_posix() for p in paths} == {
        "Library/Application Support/Google/Chrome/NativeMessagingHosts",
        "Library/Application Support/Chromium/NativeMessagingHosts",
        "Library/Application Support/Google/Chrome for Testing/NativeMessagingHosts",
    }
    removed = uninstall_host(h=tmp_path / "h", browsers=("chrome", "chromium", "chrome-for-testing"))
    assert all(not p.exists() for p in paths) and set(paths) <= set(removed)


def test_bad_extension_id_rejected(tmp_path):
    with pytest.raises(ValueError):
        install_host(extension_id="not-an-id", h=tmp_path, python=Path(sys.executable), browsers=())


def test_cli_install_uninstall(tmp_path):
    env = dict(os.environ, MIB_HOME=str(tmp_path / "h"))
    nm = tmp_path / "nm"
    r = subprocess.run([sys.executable, "-m", "memex_in_browser.install_host", "install", "--extension-id", "d" * 32,
                        "--browser", "none", "--extra-dir", str(nm)], env=env, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    assert (nm / "dev.memexinbrowser.relay.json").exists() and str(nm) in r.stdout
    r = subprocess.run([sys.executable, "-m", "memex_in_browser.install_host", "uninstall", "--browser", "none",
                        "--extra-dir", str(nm)], env=env, capture_output=True, text=True)
    assert r.returncode == 0 and not (nm / "dev.memexinbrowser.relay.json").exists()


# --- what the relay launches when the core is down ---------------------------------------------

import plistlib

from memex_in_browser import install_host as ih


def _fake_app(parent: Path, name: str, bundle_id: str) -> Path:
    app = parent / f"{name}.app"
    (app / "Contents").mkdir(parents=True)
    (app / "Contents" / "Info.plist").write_bytes(plistlib.dumps({"CFBundleIdentifier": bundle_id}))
    return app


def test_default_launch_opens_the_app_by_bundle_id(tmp_path):
    h = tmp_path / "h"
    install_host(extension_id="e" * 32, h=h, python=Path(sys.executable), browsers=(), extra_dirs=[tmp_path / "nm"])
    launch = json.loads((h / "relay.json").read_text())["launch"]
    assert launch == ["/usr/bin/open", "-g", "-b", "dev.memexinbrowser.app", "--env", f"MIB_HOME={h.absolute()}"]
    assert ih.APP_BUNDLE_ID == "dev.memexinbrowser.app"


def test_find_app_matches_the_bundle_id_not_the_name(tmp_path):
    _fake_app(tmp_path, "Memex", "com.example.other")
    broken = tmp_path / "Broken.app" / "Contents"
    broken.mkdir(parents=True)
    (broken / "Info.plist").write_text("<?xml version='1.0'?><plist><dict>\x01</dict></plist>")
    assert ih.find_app([tmp_path]) is None
    app = _fake_app(tmp_path, "Renamed", "dev.memexinbrowser.app")
    assert ih.find_app([tmp_path / "missing", tmp_path]) == app


def _run_cli(monkeypatch, capsys, tmp_path, *extra, app_dirs=()):
    monkeypatch.setenv("MIB_HOME", str(tmp_path / "h"))
    monkeypatch.setattr(ih, "APP_DIRS", tuple(str(d) for d in app_dirs))
    rc = ih.main(["install", "--extension-id", "f" * 32, "--browser", "none", "--extra-dir", str(tmp_path / "nm"),
                  *extra])
    out = capsys.readouterr()
    launch = json.loads((tmp_path / "h" / "relay.json").read_text())["launch"] if rc == 0 else None
    return rc, out, launch


def test_cli_without_the_app_says_so_and_names_the_dev_option(monkeypatch, capsys, tmp_path):
    rc, out, launch = _run_cli(monkeypatch, capsys, tmp_path, app_dirs=[tmp_path / "Applications"])
    assert rc == 0 and launch[:4] == ["/usr/bin/open", "-g", "-b", "dev.memexinbrowser.app"]
    assert "dev.memexinbrowser.app" in out.err and "not installed" in out.err and "--dev-core" in out.err


def test_cli_with_the_app_installed_prints_no_notice(monkeypatch, capsys, tmp_path):
    apps = tmp_path / "Applications"
    _fake_app(apps, "Memex in Browser", "dev.memexinbrowser.app")
    rc, out, launch = _run_cli(monkeypatch, capsys, tmp_path, app_dirs=[apps])
    assert rc == 0 and launch[2:4] == ["-b", "dev.memexinbrowser.app"] and out.err == ""


def test_cli_dev_core_launches_the_cli_core_directly(monkeypatch, capsys, tmp_path):
    rc, out, launch = _run_cli(monkeypatch, capsys, tmp_path, "--dev-core", app_dirs=[tmp_path / "Applications"])
    assert rc == 0 and launch == [sys.executable, "-I", "-m", "memex_in_browser.cli", "run"] and out.err == ""


def test_cli_dev_core_and_launch_json_conflict(monkeypatch, capsys, tmp_path):
    with pytest.raises(SystemExit):
        _run_cli(monkeypatch, capsys, tmp_path, "--dev-core", "--launch-json", '["true"]')


def test_uninstalling_one_browser_keeps_the_relay_for_the_others(tmp_path):
    h, a, b = tmp_path / "h", tmp_path / "nm-a", tmp_path / "nm-b"
    install_host(extension_id="a" * 32, h=h, python=Path(sys.executable), browsers=(), extra_dirs=[a], launch=())
    install_host(extension_id="a" * 32, h=h, python=Path(sys.executable), browsers=(), extra_dirs=[b], launch=())
    removed = uninstall_host(h=h, browsers=(), extra_dirs=[a])
    assert removed == [a / f"{HOST_NAME}.json"]
    assert (b / f"{HOST_NAME}.json").exists() and (h / "bin" / "mib-relay").exists() and (h / "relay.json").exists()
    removed = uninstall_host(h=h, browsers=(), extra_dirs=[b])
    assert b / f"{HOST_NAME}.json" in removed
    assert not (h / "bin" / "mib-relay").exists() and not (h / "relay.json").exists()


def test_a_known_browser_folder_still_holding_our_manifest_keeps_the_relay(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    h = tmp_path / "h"
    install_host(extension_id="a" * 32, h=h, python=Path(sys.executable), browsers=("chrome", "chromium"), launch=())
    (h / "relay.json").write_text('{"launch": []}')  # written by an older install: no record of manifests
    uninstall_host(h=h, browsers=("chromium",))
    assert (h / "bin" / "mib-relay").exists()
    uninstall_host(h=h, browsers=("chrome",))
    assert not (h / "bin" / "mib-relay").exists()



def test_a_manifest_that_cannot_be_read_keeps_the_shared_relay(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    h = tmp_path / "h"
    install_host(extension_id="a" * 32, h=h, python=Path(sys.executable), browsers=("chrome", "chromium"), launch=())
    chrome = Path(os.path.expanduser(ih.BROWSER_DIRS["chrome"])) / f"{HOST_NAME}.json"
    chrome.chmod(0)  # Chrome's manifest cannot be read for now; it may still be ours
    unreadable = []
    try:
        uninstall_host(h=h, browsers=("chromium",), on_unreadable=lambda p, e: unreadable.append(p))
    finally:
        chrome.chmod(0o644)
    assert (h / "bin" / "mib-relay").exists() and (h / "relay.json").exists()
    assert unreadable == [chrome]
    assert str(chrome) in json.loads((h / "relay.json").read_text())["manifests"]


def test_the_cli_says_which_manifest_it_could_not_read(tmp_path, monkeypatch, capsys):
    h, a, b = tmp_path / "h", tmp_path / "nm-a", tmp_path / "nm-b"
    monkeypatch.setenv("MIB_HOME", str(h))
    for d in (a, b):
        assert ih.main(["install", "--browser", "none", "--extra-dir", str(d), "--extension-id", "a" * 32,
                        "--launch-json", "[]"]) == 0
    other = b / f"{HOST_NAME}.json"
    other.chmod(0)
    capsys.readouterr()
    try:
        rc = ih.main(["uninstall", "--browser", "none", "--extra-dir", str(a)])
    finally:
        other.chmod(0o644)
    err = capsys.readouterr().err
    assert rc != 0 and str(other) in err and "could not read" in err
    assert (h / "bin" / "mib-relay").exists()


@pytest.mark.parametrize("damage", ["unreadable", "not json"])
def test_an_uninstall_over_a_relay_json_it_cannot_read_changes_nothing(tmp_path, damage):
    h, a, b = tmp_path / "h", tmp_path / "nm-a", tmp_path / "nm-b"
    for d in (a, b):
        install_host(extension_id="a" * 32, h=h, python=Path(sys.executable), browsers=(), extra_dirs=[d],
                     launch=["/usr/bin/true"])
    relay = h / "relay.json"
    if damage == "not json":
        relay.write_text('{"launch": ["/usr/bin/true"], "manif')
    before = relay.read_bytes()
    manifest = (a / f"{HOST_NAME}.json").read_bytes()
    if damage == "unreadable":
        relay.chmod(0)
    try:
        with pytest.raises(ih.UnexpectedFile, match=str(relay)):
            uninstall_host(h=h, browsers=(), extra_dirs=[a])
    finally:
        relay.chmod(0o600)
    assert relay.read_bytes() == before, "relay.json, with its launch command, was rewritten"
    assert (a / f"{HOST_NAME}.json").read_bytes() == manifest, "a manifest was removed"

def _cli(home: Path, mib_home: Path, cwd: Path, *args):
    env = dict(os.environ, HOME=str(home), MIB_HOME=str(mib_home))
    r = subprocess.run([sys.executable, "-m", "memex_in_browser.install_host", *args], env=env, cwd=cwd,
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return r


def test_a_relative_extra_dir_is_recorded_as_an_absolute_path(tmp_path):
    h, setup, elsewhere = tmp_path / "h", tmp_path / "setup", tmp_path / "elsewhere"
    setup.mkdir()
    elsewhere.mkdir()
    _cli(tmp_path, h, setup, "install", "--browser", "chrome", "--browser", "chromium",
         "--extra-dir", "native-profile", "--extension-id", "a" * 32, "--launch-json", "[]")
    extra = setup / "native-profile" / f"{HOST_NAME}.json"
    assert str(extra) in json.loads((h / "relay.json").read_text())["manifests"]
    # Removing both standard browsers from another folder keeps what the extra manifest still uses.
    _cli(tmp_path, h, elsewhere, "uninstall", "--browser", "chrome")
    _cli(tmp_path, h, elsewhere, "uninstall", "--browser", "chromium")
    assert extra.exists()
    assert (h / "bin" / "mib-relay").exists() and (h / "relay.json").exists()
    assert json.loads((h / "relay.json").read_text())["manifests"] == [str(extra)]


def test_uninstall_leaves_a_manifest_that_belongs_to_another_mib_home(tmp_path):
    mine, theirs = tmp_path / "mine", tmp_path / "theirs"
    _cli(tmp_path, mine, tmp_path, "install", "--browser", "chrome", "--extension-id", "a" * 32, "--launch-json", "[]")
    _cli(tmp_path, theirs, tmp_path, "install", "--browser", "chrome", "--extension-id", "a" * 32,
         "--launch-json", "[]")
    chrome = tmp_path / "Library/Application Support/Google/Chrome/NativeMessagingHosts" / f"{HOST_NAME}.json"
    assert json.loads(chrome.read_text())["path"] == str(theirs / "bin" / "mib-relay")
    r = _cli(tmp_path, mine, tmp_path, "uninstall", "--browser", "chrome")
    assert chrome.exists(), "removed a manifest that points at another MIB_HOME"
    assert json.loads(chrome.read_text())["path"] == str(theirs / "bin" / "mib-relay")
    assert "another" in r.stderr or "not ours" in r.stderr or str(chrome) in r.stderr
    assert (theirs / "bin" / "mib-relay").exists()


def test_a_failed_install_still_records_the_manifests_it_wrote(tmp_path):
    h, a, b = tmp_path / "h", tmp_path / "nm-a", tmp_path / "nm-b"
    blocker = tmp_path / "not-a-folder"
    blocker.write_text("x")
    install_host(extension_id="a" * 32, h=h, python=Path(sys.executable), browsers=(), extra_dirs=[a], launch=())
    with pytest.raises(OSError):
        install_host(extension_id="a" * 32, h=h, python=Path(sys.executable), browsers=(),
                     extra_dirs=[b, blocker / "sub"], launch=())
    recorded = json.loads((h / "relay.json").read_text())["manifests"]
    assert str(b / f"{HOST_NAME}.json") in recorded and str(a / f"{HOST_NAME}.json") in recorded
    # Removing a keeps the wrapper that b's manifest still uses.
    uninstall_host(h=h, browsers=(), extra_dirs=[a])
    assert (h / "bin" / "mib-relay").exists()



def test_the_same_data_folder_through_a_symlink_is_the_same_wrapper(tmp_path):
    real, link = tmp_path / "real", tmp_path / "link"
    a, b = tmp_path / "nm-a", tmp_path / "nm-b"
    install_host(extension_id="a" * 32, h=real, python=Path(sys.executable), browsers=(), extra_dirs=[a, b],
                 launch=())
    link.symlink_to(real, target_is_directory=True)
    removed = uninstall_host(h=link, browsers=(), extra_dirs=[a])
    assert [p.name for p in removed] == [f"{HOST_NAME}.json"] and not (a / f"{HOST_NAME}.json").exists()
    assert (b / f"{HOST_NAME}.json").exists() and (real / "bin" / "mib-relay").exists()


def _snapshot(*paths: Path) -> dict:
    return {p: (p.read_bytes(), p.stat().st_mode) if p.exists() else None for p in paths}


def test_an_install_that_writes_no_manifest_leaves_the_install_as_it_was(tmp_path):
    h, a = tmp_path / "h", tmp_path / "nm-a"
    blocker = tmp_path / "not-a-folder"
    blocker.write_text("x")
    install_host(extension_id="a" * 32, h=h, python=Path(sys.executable), browsers=(), extra_dirs=[a],
                 launch=["/usr/bin/true"])
    before = _snapshot(h / "relay.json", h / "bin" / "mib-relay", a / f"{HOST_NAME}.json")
    with pytest.raises(OSError):  # the target is a file, not a folder: no manifest is written
        install_host(extension_id="b" * 32, h=h, python=tmp_path / "other-python", browsers=(),
                     extra_dirs=[blocker], launch=["/usr/bin/false"])
    assert _snapshot(*before) == before
    assert json.loads((h / "relay.json").read_text())["launch"] == ["/usr/bin/true"]


def _fail_writing(monkeypatch, name: str):
    """Make every write of a file with this name fail, as a full disk or a permission error would."""
    real = ih._write

    def write(path, text, mode):
        if Path(path).name == name:
            raise OSError(28, "No space left on device (for the test)", str(path))
        return real(path, text, mode)

    monkeypatch.setattr(ih, "_write", write)


def test_a_failed_relay_json_write_removes_the_new_manifests_and_restores_the_old_ones(tmp_path, monkeypatch):
    h, a, c = tmp_path / "h", tmp_path / "nm-a", tmp_path / "nm-c"
    install_host(extension_id="a" * 32, h=h, python=Path(sys.executable), browsers=(), extra_dirs=[a],
                 launch=["/usr/bin/true"])
    before = _snapshot(h / "relay.json", h / "bin" / "mib-relay", a / f"{HOST_NAME}.json")
    _fail_writing(monkeypatch, "relay.json")  # the last write cannot be made
    with pytest.raises(OSError):
        install_host(extension_id="b" * 32, h=h, python=tmp_path / "other-python", browsers=(),
                     extra_dirs=[a, c], launch=["/usr/bin/false"])
    assert not (c / f"{HOST_NAME}.json").exists(), "a manifest written by the failed install is left behind"
    assert _snapshot(*before) == before  # the old manifest, wrapper and relay.json are as they were


def test_the_cli_fails_and_says_why_when_relay_json_cannot_be_written(tmp_path, monkeypatch, capsys):
    h, nm = tmp_path / "h", tmp_path / "nm"
    monkeypatch.setenv("MIB_HOME", str(h))
    _fail_writing(monkeypatch, "relay.json")
    rc = ih.main(["install", "--browser", "none", "--extra-dir", str(nm), "--extension-id", "a" * 32,
                  "--launch-json", "[]"])
    err = capsys.readouterr().err
    assert rc != 0
    assert "install failed" in err and "relay.json" in err
    assert not (nm / f"{HOST_NAME}.json").exists()


def _xattr(*args):
    return subprocess.run(["/usr/bin/xattr", *args], capture_output=True, text=True)


@pytest.mark.skipif(not Path("/usr/bin/xattr").exists(), reason="needs macOS xattr")
def test_a_failed_install_puts_back_the_original_files_themselves(tmp_path, monkeypatch):
    # The old manifest is a symlink to the owner's file and the wrapper has an extended attribute; a
    # rollback must put those very files back, not copies of their bytes.
    h, a, b = tmp_path / "h", tmp_path / "nm-a", tmp_path / "nm-b"
    [manifest] = install_host(extension_id="a" * 32, h=h, python=Path(sys.executable), browsers=(),
                              extra_dirs=[a], launch=["/usr/bin/true"])
    backing = tmp_path / "owner-manifest.json"
    manifest.rename(backing)
    manifest.symlink_to(backing)
    wrapper = h / "bin" / "mib-relay"
    assert _xattr("-w", "dev.test.marker", "present", str(wrapper)).returncode == 0
    (a / f"{HOST_NAME}.json.undo").mkdir()  # a fixed scratch name in the way must not matter
    backing_before = backing.read_bytes()
    _fail_writing(monkeypatch, "relay.json")
    with pytest.raises(OSError):
        install_host(extension_id="b" * 32, h=h, python=tmp_path / "other-python", browsers=(),
                     extra_dirs=[a, b], launch=["/usr/bin/false"])
    assert manifest.is_symlink() and os.readlink(manifest) == str(backing)
    assert backing.read_bytes() == backing_before
    assert _xattr("-p", "dev.test.marker", str(wrapper)).stdout.strip() == "present"
    assert not (b / f"{HOST_NAME}.json").exists()
    assert sorted(p.name for p in a.iterdir()) == [f"{HOST_NAME}.json", f"{HOST_NAME}.json.undo"]
    assert sorted(p.name for p in (h / "bin").iterdir()) == ["mib-relay"]


def test_a_successful_install_leaves_no_set_aside_files(tmp_path):
    h, a = tmp_path / "h", tmp_path / "nm-a"
    for ext in ("a", "b"):
        install_host(extension_id=ext * 32, h=h, python=Path(sys.executable), browsers=(), extra_dirs=[a],
                     launch=[])
    assert sorted(p.name for p in a.iterdir()) == [f"{HOST_NAME}.json"]
    assert sorted(p.name for p in (h / "bin").iterdir()) == ["mib-relay"]
    assert sorted(p.name for p in h.iterdir()) == ["bin", "relay.json"]


def _block_putting_back(monkeypatch, blocked: Path, times: int | None = None):
    """Make renaming a set-aside original back to blocked fail: every time, or only the first times tries."""
    real = os.rename
    left = [times]

    def rename(src, dst):
        if Path(dst) == blocked and Path(src).name.startswith("." + blocked.name + ".") and left[0] != 0:
            if left[0] is not None:
                left[0] -= 1
            raise PermissionError(13, "blocked for the test", str(dst))
        return real(src, dst)

    monkeypatch.setattr(os, "rename", rename)
    return left  # [0] once every blocked try has been used


def test_a_rollback_that_cannot_put_a_file_back_says_which_and_where_the_original_is(tmp_path, monkeypatch):
    h, a = tmp_path / "h", tmp_path / "nm-a"
    [manifest] = install_host(extension_id="a" * 32, h=h, python=Path(sys.executable), browsers=(),
                              extra_dirs=[a], launch=["/usr/bin/true"])
    original = manifest.read_bytes()
    _fail_writing(monkeypatch, "relay.json")
    _block_putting_back(monkeypatch, manifest)
    with pytest.raises(ih.RestoreError) as e:
        install_host(extension_id="c" * 32, h=h, python=Path(sys.executable), browsers=(), extra_dirs=[a],
                     launch=["/usr/bin/false"])
    msg = str(e.value)
    assert str(manifest) in msg
    [aside] = [p for p in a.iterdir() if p.name != manifest.name]
    assert str(aside) in msg and aside.read_bytes() == original


def test_a_put_back_that_works_on_the_second_try_reports_the_write_error(tmp_path, monkeypatch):
    h, a = tmp_path / "h", tmp_path / "nm-a"
    install_host(extension_id="a" * 32, h=h, python=Path(sys.executable), browsers=(), extra_dirs=[a],
                 launch=["/usr/bin/true"])
    manifest = a / f"{HOST_NAME}.json"
    before = _snapshot(h / "relay.json", h / "bin" / "mib-relay", manifest)
    _fail_writing(monkeypatch, manifest.name)
    left = _block_putting_back(monkeypatch, manifest, times=1)  # the put-back right after the failed write fails once
    with pytest.raises(OSError) as e:
        install_host(extension_id="c" * 32, h=h, python=Path(sys.executable), browsers=(), extra_dirs=[a],
                     launch=["/usr/bin/false"])
    assert left == [0], "the put-back was never blocked"
    assert not isinstance(e.value, ih.RestoreError), "every file is back, yet the error says one is not"
    assert e.value.errno == 28
    assert _snapshot(*before) == before
    assert sorted(p.name for p in a.iterdir()) == [manifest.name]  # no set-aside original left
    assert sorted(p.name for p in (h / "bin").iterdir()) == ["mib-relay"]


def test_the_cli_fails_when_a_rollback_cannot_put_a_file_back(tmp_path, monkeypatch, capsys):
    h, nm = tmp_path / "h", tmp_path / "nm"
    monkeypatch.setenv("MIB_HOME", str(h))
    args = ["install", "--browser", "none", "--extra-dir", str(nm), "--extension-id", "a" * 32, "--launch-json", "[]"]
    assert ih.main(args) == 0
    manifest = nm / f"{HOST_NAME}.json"
    _fail_writing(monkeypatch, "relay.json")
    _block_putting_back(monkeypatch, manifest)
    capsys.readouterr()
    assert ih.main(args) != 0
    err = capsys.readouterr().err
    assert "install failed" in err and str(manifest) in err and "kept at" in err


def test_install_leaves_a_file_that_happens_to_have_the_scratch_name_alone(tmp_path):
    h, a = tmp_path / "h", tmp_path / "nm-a"
    h.mkdir()
    a.mkdir()
    owner = {h / "relay.json.tmp": "owner relay notes", a / f"{HOST_NAME}.json.tmp": "owner manifest notes"}
    for path, text in owner.items():
        path.write_text(text)
    install_host(extension_id="a" * 32, h=h, python=Path(sys.executable), browsers=(), extra_dirs=[a], launch=[])
    assert {p: p.read_text() for p in owner} == owner
    assert json.loads((h / "relay.json").read_text())["launch"] == []


@pytest.mark.parametrize("action", ["install", "uninstall"])
def test_an_install_or_uninstall_waits_while_another_holds_the_data_folder(tmp_path, monkeypatch, action):
    h, a = tmp_path / "h", tmp_path / "nm-a"
    if action == "uninstall":
        install_host(extension_id="a" * 32, h=h, python=Path(sys.executable), browsers=(), extra_dirs=[a], launch=[])
    else:
        h.mkdir()
    run = {
        "install": lambda: install_host(extension_id="b" * 32, h=h, python=Path(sys.executable), browsers=(),
                                        extra_dirs=[a], launch=[]),
        "uninstall": lambda: uninstall_host(h=h, browsers=(), extra_dirs=[a]),
    }[action]
    errors: list[BaseException] = []

    def work():
        try:
            run()
        except BaseException as e:  # a thread's error never reaches join(); keep it for the test
            errors.append(e)

    done = threading.Thread(target=work)
    reached = threading.Event()  # the run has come to taking the lock, so the wait below means something
    real_flock = fcntl.flock

    def flock(fd, op):
        if threading.current_thread() is done:
            reached.set()
        return real_flock(fd, op)

    monkeypatch.setattr(fcntl, "flock", flock)
    before = {p: p.read_bytes() for p in a.glob("*")} if a.exists() else {}
    held = os.open(h, os.O_RDONLY)  # another install of the same data folder, part way through
    real_flock(held, fcntl.LOCK_EX)
    try:
        done.start()
        assert reached.wait(5), f"{action} never tried to take the lock on the data folder"
        done.join(0.3)
        assert done.is_alive(), f"{action} ran while another install held the data folder"
        assert ({p: p.read_bytes() for p in a.glob("*")} if a.exists() else {}) == before
    finally:
        real_flock(held, fcntl.LOCK_UN)
        os.close(held)
        done.join(5)
    assert not done.is_alive() and errors == []
    manifest = a / f"{HOST_NAME}.json"
    assert manifest.exists() == (action == "install")


@pytest.mark.parametrize("damage", ["unreadable", "not json"])
def test_an_install_over_a_relay_json_it_cannot_read_changes_nothing(tmp_path, damage):
    h, a, b = tmp_path / "h", tmp_path / "nm-a", tmp_path / "nm-b"
    [old] = install_host(extension_id="a" * 32, h=h, python=Path(sys.executable), browsers=(), extra_dirs=[a],
                         launch=["/usr/bin/true"])
    relay, wrapper = h / "relay.json", h / "bin" / "mib-relay"
    if damage == "not json":
        relay.write_text('{"launch": ["/usr/bin/true"], "manif')
    before = {p: (p.stat().st_ino, p.read_bytes()) for p in (relay, wrapper, old)}
    if damage == "unreadable":
        relay.chmod(0)
    try:
        with pytest.raises(OSError) as e:
            install_host(extension_id="b" * 32, h=h, python=tmp_path / "other-python", browsers=(), extra_dirs=[b],
                         launch=["/usr/bin/false"])
    finally:
        relay.chmod(0o600)
    assert str(relay) in str(e.value)
    assert {p: (p.stat().st_ino, p.read_bytes()) for p in (relay, wrapper, old)} == before
    assert not (b / f"{HOST_NAME}.json").exists()
    assert sorted(p.name for p in h.iterdir()) == ["bin", "relay.json"]


def test_the_cli_install_fails_and_names_a_relay_json_it_cannot_read(tmp_path, monkeypatch, capsys):
    h, a, b = tmp_path / "h", tmp_path / "nm-a", tmp_path / "nm-b"
    monkeypatch.setenv("MIB_HOME", str(h))
    args = ["install", "--browser", "none", "--extension-id", "a" * 32, "--launch-json", "[]", "--extra-dir"]
    assert ih.main([*args, str(a)]) == 0
    relay = h / "relay.json"
    relay.chmod(0)
    capsys.readouterr()
    try:
        rc = ih.main([*args, str(b)])
    finally:
        relay.chmod(0o600)
    err = capsys.readouterr().err
    assert rc == 1 and str(relay) in err
    assert not (b / f"{HOST_NAME}.json").exists()


def test_relay_json_is_replaced_in_one_step_and_never_missing(tmp_path, monkeypatch):
    h, a, b = tmp_path / "h", tmp_path / "nm-a", tmp_path / "nm-b"
    install_host(extension_id="a" * 32, h=h, python=Path(sys.executable), browsers=(), extra_dirs=[a],
                 launch=["/usr/bin/true"])
    relay = h / "relay.json"
    old = relay.read_bytes()
    seen = []
    synced: set[tuple[int, int]] = set()  # (device, inode) of every file fsynced, not fd numbers (reused)
    real_write, real_fsync, real_replace = ih._write, os.fsync, os.replace

    def write(path, text, mode):
        if Path(path) == relay:  # what a process killed at this moment would leave
            seen.append((relay.exists(), relay.exists() and relay.read_bytes() == old))
        return real_write(path, text, mode)

    def fsync(fd):
        st = os.fstat(fd)
        synced.add((st.st_dev, st.st_ino))
        return real_fsync(fd)

    def replace(src, dst):
        if Path(dst) == relay:  # the moment before the swap: the old one is still whole, the new one on disk
            st = os.stat(src)
            seen.append(("old there", relay.exists() and relay.read_bytes() == old))
            seen.append(("this file synced", (st.st_dev, st.st_ino) in synced))
        return real_replace(src, dst)

    monkeypatch.setattr(ih, "_write", write)
    monkeypatch.setattr(os, "fsync", fsync)
    monkeypatch.setattr(os, "replace", replace)
    install_host(extension_id="a" * 32, h=h, python=Path(sys.executable), browsers=(), extra_dirs=[b],
                 launch=["/usr/bin/true"])
    assert seen == [(True, True), ("old there", True), ("this file synced", True)]
    assert not list(h.glob(".relay.json.*"))
    assert sorted(json.loads(relay.read_text())["manifests"]) == [str(a / f"{HOST_NAME}.json"),
                                                                  str(b / f"{HOST_NAME}.json")]


_KILLED_INSTALL = r"""
import os, signal, sys
from pathlib import Path
from memex_in_browser import install_host as ih

h, b, point = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3]
if point == "wrapper set aside":
    real_move_aside = ih._Undo._move_aside

    def move_aside(*args):
        aside = real_move_aside(*args)
        if any(isinstance(x, (str, Path)) and Path(x).name == "mib-relay" for x in args):
            os.kill(os.getpid(), signal.SIGKILL)
        return aside

    ih._Undo._move_aside = move_aside if not isinstance(ih._Undo.__dict__["_move_aside"], staticmethod) \
        else staticmethod(move_aside)
else:  # "new manifest written"
    real_write = ih._write

    def write(path, text, mode):
        real_write(path, text, mode)
        if Path(path).name == ih.HOST_NAME + ".json":
            os.kill(os.getpid(), signal.SIGKILL)

    ih._write = write
ih.install_host(extension_id="b" * 32, h=h, python=Path(sys.executable), browsers=(), extra_dirs=[b],
                launch=["/usr/bin/false"])
"""


@pytest.mark.parametrize("point", ["wrapper set aside", "new manifest written"])
@pytest.mark.parametrize("then", ["install", "uninstall"])
def test_the_next_run_rolls_back_an_install_that_was_killed(tmp_path, monkeypatch, capsys, point, then):
    h, a, b = tmp_path / "h", tmp_path / "nm-a", tmp_path / "nm-b"
    monkeypatch.setenv("MIB_HOME", str(h))
    install_host(extension_id="a" * 32, h=h, python=Path(sys.executable), browsers=(), extra_dirs=[a],
                 launch=["/usr/bin/true"])
    wrapper, relay, old = h / "bin" / "mib-relay", h / "relay.json", a / f"{HOST_NAME}.json"
    before = _snapshot(wrapper, relay, old)
    killed = subprocess.run([sys.executable, "-c", _KILLED_INSTALL, str(h), str(b), point], capture_output=True)
    assert killed.returncode == -9, killed.stderr  # the install was killed part way through
    left_behind = [p for d in (h, h / "bin", a, b) if d.exists() for p in d.iterdir() if p.name.endswith(".orig")]
    assert left_behind or (b / f"{HOST_NAME}.json").exists()

    capsys.readouterr()
    if then == "install":
        rc = ih.main(["install", "--browser", "none", "--extension-id", "a" * 32, "--launch-json", '["/usr/bin/true"]',
                      "--extra-dir", str(b)])
    else:
        rc = ih.main(["uninstall", "--browser", "none", "--extra-dir", str(b)])
    err = capsys.readouterr().err
    assert rc == 0, err
    assert "interrupted install" in err  # the recovery says what it did
    assert not [p for d in (h, h / "bin", a, b) if d.exists() for p in d.iterdir()
                if p.name.endswith((".orig", ".tmp")) or p.name == "install.journal"]
    if then == "install":
        assert sorted(json.loads(relay.read_text())["manifests"]) == [str(old), str(b / f"{HOST_NAME}.json")]
        uninstall_host(h=h, browsers=(), extra_dirs=[b])  # removing only the new one keeps the shared wrapper
        assert not (b / f"{HOST_NAME}.json").exists()
    assert _snapshot(wrapper, old) == {k: before[k] for k in (wrapper, old)}
    assert json.loads(relay.read_text())["manifests"] == [str(old)]


_BAD_RELAY = {
    "dangling link": None,
    "manifests is an object": {"launch": [], "manifests": {"/x/dev.memexinbrowser.relay.json": 1}},
    "a manifest path is relative": {"launch": [], "manifests": ["nm/dev.memexinbrowser.relay.json"]},
    "a manifest path is not text": {"launch": [], "manifests": [7]},
    "launch is text": {"launch": "/usr/bin/true", "manifests": []},
    "launch holds a number": {"launch": ["/usr/bin/true", 1], "manifests": []},
    "no launch": {"manifests": []},
    "an unknown key": {"launch": [], "manifests": [], "extra": True},
    "not UTF-8": b"\xff",
}


@pytest.mark.parametrize("damage", list(_BAD_RELAY))
@pytest.mark.parametrize("action", ["install", "uninstall"])
def test_a_relay_json_of_an_unexpected_shape_changes_nothing(tmp_path, monkeypatch, capsys, damage, action):
    h, a, b = tmp_path / "h", tmp_path / "nm-a", tmp_path / "nm-b"
    monkeypatch.setenv("MIB_HOME", str(h))
    args = ["install", "--browser", "none", "--extension-id", "a" * 32, "--launch-json", "[]", "--extra-dir"]
    assert ih.main([*args, str(a)]) == 0
    relay = h / "relay.json"
    if damage == "dangling link":
        relay.unlink()
        relay.symlink_to(tmp_path / "gone.json")
    elif isinstance(_BAD_RELAY[damage], bytes):
        relay.write_bytes(_BAD_RELAY[damage])
    else:
        relay.write_text(json.dumps(_BAD_RELAY[damage]))
    files = [relay, h / "bin" / "mib-relay", a / f"{HOST_NAME}.json"]
    before = {p: (os.lstat(p).st_ino, os.readlink(p) if p.is_symlink() else p.read_bytes()) for p in files}
    capsys.readouterr()
    rc = ih.main([*args, str(b)] if action == "install" else ["uninstall", "--browser", "none", "--extra-dir", str(a)])
    err = capsys.readouterr().err
    assert rc == 1 and str(relay) in err, err
    assert {p: (os.lstat(p).st_ino, os.readlink(p) if p.is_symlink() else p.read_bytes()) for p in files} == before
    assert not (b / f"{HOST_NAME}.json").exists()
    assert sorted(p.name for p in h.iterdir()) == ["bin", "relay.json"]


def _bad_journals(h: Path, a: Path, work: Path) -> dict[str, object]:
    wrapper, manifest = str(h / "bin" / "mib-relay"), str(a / f"{HOST_NAME}.json")
    return {
        "a relative target": {"files": [["victim.txt", None]], "relay": None},
        "a target this install does not write": {"files": [[str(work / "victim.txt"), None]], "relay": None},
        "another data folder's wrapper": {"files": [[str(work / "bin" / "mib-relay"), None]], "relay": None},
        "an original set aside in another folder": {"files": [[wrapper, str(work / ".mib-relay.0123456789ab.orig")]],
                                                   "relay": None},
        "an original set aside under another name": {"files": [[manifest, str(work / "victim.txt")]],
                                                     "relay": None},
        "an entry of three": {"files": [[manifest, None, None]], "relay": None},
        "files is an object": {"files": {manifest: None}, "relay": None},
        "relay is not text": {"files": [], "relay": 7},
        # The installed manifest marked as new, with relay text install would never write: taken as "not done",
        # this would remove the manifest, and then the uninstall the wrapper.
        "relay text that is not JSON": {"files": [[manifest, None]], "relay": "not valid relay JSON"},
        "relay text with launch not a list": {"files": [[manifest, None]],
                                              "relay": json.dumps({"launch": 1, "manifests": []})},
        "relay text with an unknown key": {"files": [[manifest, None]],
                                           "relay": json.dumps({"launch": [], "manifests": [], "extra": 1})},
        "relay text with a relative manifest": {"files": [[manifest, None]],
                                                "relay": json.dumps({"launch": [], "manifests": ["x.json"]})},
        "an unknown key": {"files": [], "relay": None, "extra": True},
        "not an object": [],
        "not UTF-8": b"\xff",
    }


_BAD_JOURNAL_NAMES = list(_bad_journals(Path("/h"), Path("/a"), Path("/w")))


@pytest.mark.parametrize("damage", _BAD_JOURNAL_NAMES)
@pytest.mark.parametrize("action", ["install", "uninstall"])
def test_a_journal_of_an_unexpected_shape_changes_nothing(tmp_path, monkeypatch, capsys, damage, action):
    h, a, work = tmp_path / "h", tmp_path / "nm-a", tmp_path / "work"
    monkeypatch.setenv("MIB_HOME", str(h))
    assert ih.main(["install", "--browser", "none", "--extension-id", "a" * 32, "--launch-json", "[]",
                    "--extra-dir", str(a)]) == 0
    work.mkdir()
    (work / "victim.txt").write_text("not ours\n")
    (work / ".mib-relay.0123456789ab.orig").write_text("not ours either\n")
    monkeypatch.chdir(work)  # where a relative path in the journal would land
    journal = h / "install.journal"
    bad = _bad_journals(h, a, work)[damage]
    journal.write_bytes(bad) if isinstance(bad, bytes) else journal.write_text(json.dumps(bad))
    paths = [h / "relay.json", h / "bin" / "mib-relay", a / f"{HOST_NAME}.json", journal, *work.iterdir()]
    before = _snapshot(*paths)
    capsys.readouterr()
    if action == "install":
        rc = ih.main(["install", "--browser", "none", "--extension-id", "a" * 32, "--launch-json", "[]",
                      "--extra-dir", str(a)])
    else:
        rc = ih.main(["uninstall", "--browser", "none", "--extra-dir", str(a)])
    err = capsys.readouterr().err
    assert rc == 1, err
    assert str(journal) in err and "nothing was changed" in err
    assert _snapshot(*paths) == before
    assert sorted(p.name for p in work.iterdir()) == [".mib-relay.0123456789ab.orig", "victim.txt"]


def test_an_entry_outside_this_install_is_never_recorded(tmp_path, monkeypatch):
    h = tmp_path / "h"
    (h / "bin").mkdir(parents=True)
    monkeypatch.chdir(tmp_path)  # where the relative path would land if it were written
    undo = ih._Undo(h / "install.journal")
    with pytest.raises(ih.UnexpectedFile, match="install.journal"):
        undo.write(Path("victim.txt"), "x", 0o600)
    with pytest.raises(ih.UnexpectedFile, match="install.journal"):
        undo.write(tmp_path / "victim.txt", "x", 0o600)
    assert not (h / "install.journal").exists() and not (tmp_path / "victim.txt").exists()
    with pytest.raises(ih.UnexpectedFile, match="install.journal"):
        undo.committing("not valid relay JSON")  # the same check as relay.json itself, before it is recorded
    assert not (h / "install.journal").exists()


def _tree(*dirs: Path) -> dict:
    return {p: (p.read_bytes(), p.lstat().st_mode) for d in dirs if d.exists() for p in sorted(d.iterdir())
            if not p.is_dir()}


@pytest.mark.parametrize("blocked", ["a folder that cannot be changed", "an original that is missing"])
@pytest.mark.parametrize("then", ["install", "uninstall"])
def test_a_recovery_that_cannot_finish_changes_nothing(tmp_path, monkeypatch, capsys, blocked, then):
    h, a, b = tmp_path / "h", tmp_path / "nm-a", tmp_path / "nm-b"
    monkeypatch.setenv("MIB_HOME", str(h))
    install_host(extension_id="a" * 32, h=h, python=Path(sys.executable), browsers=(), extra_dirs=[a],
                 launch=["/usr/bin/true"])
    point = "new manifest written" if blocked == "a folder that cannot be changed" else "wrapper set aside"
    killed = subprocess.run([sys.executable, "-c", _KILLED_INSTALL, str(h), str(b), point], capture_output=True)
    assert killed.returncode == -9, killed.stderr
    if blocked == "a folder that cannot be changed":
        stuck = b / f"{HOST_NAME}.json"
        b.chmod(0o500)  # the new manifest there cannot be removed; the wrapper in h/bin could be put back
    else:
        [aside] = (h / "bin").glob(".mib-relay.*.orig")
        aside.unlink()  # the wrapper was set aside and is gone from both places
        stuck = h / "bin" / "mib-relay"
    before = _tree(h, h / "bin", a, b)
    assert (h / "install.journal") in before
    capsys.readouterr()
    try:
        if then == "install":
            rc = ih.main(["install", "--browser", "none", "--extension-id", "a" * 32, "--launch-json", "[]",
                          "--extra-dir", str(a)])
        else:
            rc = ih.main(["uninstall", "--browser", "none", "--extra-dir", str(a)])
        after = _tree(h, h / "bin", a, b)
    finally:
        if b.exists():
            b.chmod(0o700)
    err = capsys.readouterr().err
    assert rc == 1, err
    assert str(stuck) in err and "nothing was changed" in err and str(h / "install.journal") in err
    assert after == before


@pytest.mark.parametrize("then", ["install", "uninstall"])
def test_a_recovery_that_cannot_take_a_folders_lock_changes_nothing(tmp_path, monkeypatch, capsys, then):
    h, a = tmp_path / "h", tmp_path / "nm-a"
    monkeypatch.setenv("MIB_HOME", str(h))
    install_host(extension_id="a" * 32, h=h, python=Path(sys.executable), browsers=(), extra_dirs=[a],
                 launch=["/usr/bin/true"])
    wrapper, manifest = h / "bin" / "mib-relay", a / f"{HOST_NAME}.json"
    installed = _snapshot(wrapper, manifest)
    # Killed after both the wrapper and a's manifest were set aside and written: both are to be put back.
    killed = subprocess.run([sys.executable, "-c", _KILLED_INSTALL, str(h), str(a), "new manifest written"],
                            capture_output=True)
    assert killed.returncode == -9, killed.stderr
    before = _tree(h, h / "bin", a)
    assert (h / "install.journal") in before and _snapshot(wrapper, manifest) != installed
    monkeypatch.setattr(ih, "SHARED_WAIT", 0.2)
    args = {"install": ["install", "--browser", "none", "--extension-id", "a" * 32, "--launch-json",
                        '["/usr/bin/true"]', "--extra-dir", str(a)],
            "uninstall": ["uninstall", "--browser", "none", "--extra-dir", str(tmp_path / "nm-none")]}[then]
    capsys.readouterr()
    held = os.open(a, os.O_RDONLY)  # only the lock on a, the folder a put-back needs, is held elsewhere
    fcntl.flock(held, fcntl.LOCK_EX)
    try:
        rc = ih.main(args)
        after = _tree(h, h / "bin", a)
    finally:
        os.close(held)
    err = capsys.readouterr().err
    assert rc == 1, err
    assert f"'{a}'" in err and "nothing was changed" in err and str(h / "install.journal") in err
    assert after == before  # the wrapper is not put back on its own
    assert ih.main(args) == 0, capsys.readouterr().err  # once the folder is free, everything is put back
    assert _snapshot(wrapper, manifest) == installed
    assert not (h / "install.journal").exists() and not list(a.glob(".*.orig"))


@pytest.mark.parametrize("left", ["by a killed install", "with no journal"])
@pytest.mark.parametrize("then", ["install", "uninstall"])
def test_the_next_run_removes_scratch_files_with_our_names_only(tmp_path, monkeypatch, capsys, left, then):
    h, a, b = tmp_path / "h", tmp_path / "nm-a", tmp_path / "nm-b"
    monkeypatch.setenv("MIB_HOME", str(h))
    install_host(extension_id="a" * 32, h=h, python=Path(sys.executable), browsers=(), extra_dirs=[a],
                 launch=["/usr/bin/true"])
    ours = [h / ".install.journal.abcd1234.tmp", h / "bin" / ".mib-relay.k_9x2m0q.tmp"]
    others = [h / "relay.json.tmp", h / "notes.tmp", h / ".relay.json.abc.tmp", h / ".install.journal.tmp",
              h / "bin" / ".mib-relay.ABCD1234.tmp", a / ".other.json.abcd1234.tmp"]
    if left == "by a killed install":
        killed = subprocess.run([sys.executable, "-c", _KILLED_INSTALL, str(h), str(b), "new manifest written"],
                                capture_output=True)
        assert killed.returncode == -9, killed.stderr
        ours += [h / ".relay.json.qwer_tyu.tmp", b / f".{HOST_NAME}.json.zz00zz00.tmp"]
        others += [b / f"{HOST_NAME}.json.tmp", b / f".{HOST_NAME}.json.zz00zz00.tmp.bak"]
    for p in ours + others:
        p.write_text("scratch\n")
    if left == "by a killed install":  # a manifest's scratch file in a browser folder holds this install's manifest
        (b / f".{HOST_NAME}.json.zz00zz00.tmp").write_text(json.dumps({"path": str(h / "bin" / "mib-relay")}))
    capsys.readouterr()
    if then == "install":
        rc = ih.main(["install", "--browser", "none", "--extension-id", "a" * 32, "--launch-json", "[]",
                      "--extra-dir", str(a)])
    else:
        rc = ih.main(["uninstall", "--browser", "none", "--extra-dir", str(b)])
    err = capsys.readouterr().err
    assert rc == 0, err
    assert [p for p in ours if os.path.lexists(p)] == []
    assert [p for p in others if not p.exists()] == []
    assert all(str(p) in err for p in ours)  # each removal is reported


@pytest.mark.parametrize("launch", [[1], "/usr/bin/true", ["/usr/bin/true", None]])
def test_install_never_writes_a_launch_it_would_not_read_back(tmp_path, launch):
    h = tmp_path / "h"
    with pytest.raises(ValueError, match="launch"):
        install_host(extension_id="a" * 32, h=h, python=Path(sys.executable), browsers=(),
                     extra_dirs=[tmp_path / "nm"], launch=launch)
    assert not h.exists() and not (tmp_path / "nm").exists()


@pytest.mark.parametrize("launch_json", ["[1]", '"/usr/bin/true"', "[", "{}"])
def test_the_cli_refuses_a_launch_json_that_is_not_a_list_of_text(tmp_path, monkeypatch, capsys, launch_json):
    h = tmp_path / "h"
    monkeypatch.setenv("MIB_HOME", str(h))
    with pytest.raises(SystemExit) as exit_:
        ih.main(["install", "--browser", "none", "--extension-id", "a" * 32, "--launch-json", launch_json,
                 "--extra-dir", str(tmp_path / "nm")])
    assert exit_.value.code == 2
    assert "--launch-json" in capsys.readouterr().err
    assert not (h / "relay.json").exists() and not (tmp_path / "nm").exists()


@pytest.mark.parametrize("killed_through", ["the real path", "a link to it"])
@pytest.mark.parametrize("then", ["install", "uninstall"])
def test_a_killed_install_is_recovered_through_another_path_to_its_data_folder(tmp_path, monkeypatch, capsys,
                                                                               killed_through, then):
    real, link, a, b = tmp_path / "h", tmp_path / "h-link", tmp_path / "nm-a", tmp_path / "nm-b"
    install_host(extension_id="a" * 32, h=real, python=Path(sys.executable), browsers=(), extra_dirs=[a],
                 launch=["/usr/bin/true"])
    link.symlink_to(real, target_is_directory=True)
    first, second = (real, link) if killed_through == "the real path" else (link, real)
    wrapper = real / "bin" / "mib-relay"
    before = _snapshot(wrapper)
    killed = subprocess.run([sys.executable, "-c", _KILLED_INSTALL, str(first), str(b), "wrapper set aside"],
                            capture_output=True)
    assert killed.returncode == -9, killed.stderr
    assert not wrapper.exists()  # set aside, then killed
    scratch = real / "bin" / ".mib-relay.abcd1234.tmp"  # in a folder the recovery reaches by both names
    scratch.write_text("scratch\n")
    monkeypatch.setenv("MIB_HOME", str(second))
    capsys.readouterr()
    if then == "install":
        rc = ih.main(["install", "--browser", "none", "--extension-id", "a" * 32, "--launch-json",
                      '["/usr/bin/true"]', "--extra-dir", str(a)])
    else:
        rc = ih.main(["uninstall", "--browser", "none", "--extra-dir", str(b)])
    err = capsys.readouterr().err
    assert rc == 0, err
    assert "rolled back an interrupted install" in err
    assert not (real / "install.journal").exists()
    assert not list((real / "bin").glob(".mib-relay.*"))
    assert err.count(scratch.name) == 1
    if then == "uninstall":
        assert _snapshot(wrapper) == before


@pytest.mark.parametrize("dirs", ["only that folder", "after a folder that works"])
def test_a_folder_where_a_manifest_would_go_is_left_alone(tmp_path, monkeypatch, capsys, dirs):
    h, good, bad = tmp_path / "h", tmp_path / "nm-good", tmp_path / "nm-bad"
    monkeypatch.setenv("MIB_HOME", str(h))
    in_the_way = bad / f"{HOST_NAME}.json"
    in_the_way.mkdir(parents=True)
    (in_the_way / "keep.txt").write_text("someone else's\n")
    extra = [bad] if dirs == "only that folder" else [good, bad]
    args = ["install", "--browser", "none", "--extension-id", "a" * 32, "--launch-json", "[]"]
    rc = ih.main([*args, *(x for d in extra for x in ("--extra-dir", str(d)))])
    err = capsys.readouterr().err
    assert rc == 1 and str(in_the_way) in err, err
    assert in_the_way.is_dir() and (in_the_way / "keep.txt").read_text() == "someone else's\n"
    assert sorted(p.name for p in bad.iterdir()) == [in_the_way.name]  # nothing set aside next to it
    assert not (h / "install.journal").exists()
    if dirs == "only that folder":
        assert not (h / "relay.json").exists() and not (h / "bin" / "mib-relay").exists()
    else:
        assert json.loads((h / "relay.json").read_text())["manifests"] == [str(good / f"{HOST_NAME}.json")]
    # The next run is not held up by it.
    assert ih.main([*args, "--extra-dir", str(good)]) == 0, capsys.readouterr().err


_KILLED_SETTING_ASIDE_THE_SECOND = r"""
import os, signal, sys
from pathlib import Path
from memex_in_browser import install_host as ih

h, second = Path(sys.argv[1]), Path(sys.argv[2])
real_move_aside = ih._Undo._move_aside


def move_aside(path, aside):
    real_move_aside(path, aside)
    if Path(path).parent == second:
        os.kill(os.getpid(), signal.SIGKILL)


ih._Undo._move_aside = staticmethod(move_aside)
ih.install_host(extension_id="b" * 32, h=h, python=Path(sys.executable), browsers=(),
                extra_dirs=[Path(a) for a in sys.argv[3:]], launch=["/usr/bin/false"])
"""


@pytest.mark.parametrize("then", ["install", "uninstall"])
def test_a_rollback_removes_a_file_it_wrote_under_two_names(tmp_path, monkeypatch, capsys, then):
    h, a, nm, link = tmp_path / "h", tmp_path / "nm-a", tmp_path / "nm", tmp_path / "nm-link"
    monkeypatch.setenv("MIB_HOME", str(h))
    install_host(extension_id="a" * 32, h=h, python=Path(sys.executable), browsers=(), extra_dirs=[a],
                 launch=["/usr/bin/true"])
    nm.mkdir()
    link.symlink_to(nm, target_is_directory=True)
    before = _tree(h, h / "bin", a, nm)
    # The install writes nm's manifest (new), then finds the same file through the link and sets it aside.
    killed = subprocess.run([sys.executable, "-c", _KILLED_SETTING_ASIDE_THE_SECOND, str(h), str(link), str(nm),
                             str(link)], capture_output=True)
    assert killed.returncode == -9, killed.stderr
    assert not (nm / f"{HOST_NAME}.json").exists() and list(nm.glob(".*.orig"))
    capsys.readouterr()
    if then == "install":
        rc = ih.main(["install", "--browser", "none", "--extension-id", "a" * 32, "--launch-json",
                      '["/usr/bin/true"]', "--extra-dir", str(a)])
    else:
        rc = ih.main(["uninstall", "--browser", "none", "--extra-dir", str(tmp_path / "nm-none")])
    err = capsys.readouterr().err
    assert rc == 0, err
    assert _tree(h, h / "bin", a, nm) == before, "a file the interrupted install wrote is still there"


def test_a_folder_with_nothing_to_undo_may_be_read_only(tmp_path, monkeypatch, capsys):
    h, a, b = tmp_path / "h", tmp_path / "nm-a", tmp_path / "nm-b"
    monkeypatch.setenv("MIB_HOME", str(h))
    install_host(extension_id="a" * 32, h=h, python=Path(sys.executable), browsers=(), extra_dirs=[a],
                 launch=["/usr/bin/true"])
    killed = subprocess.run([sys.executable, "-c", _KILLED_INSTALL, str(h), str(b), "new manifest written"],
                            capture_output=True)
    assert killed.returncode == -9, killed.stderr
    (b / f"{HOST_NAME}.json").unlink()  # gone already: the recovery has nothing to do in b
    b.chmod(0o500)
    try:
        rc = ih.main(["uninstall", "--browser", "none", "--extra-dir", str(tmp_path / "nm-none")])
    finally:
        b.chmod(0o700)
    err = capsys.readouterr().err
    assert rc == 0, err
    assert not (h / "install.journal").exists()


@pytest.mark.parametrize("since", ["another data folder installed there", "it cannot be read"])
def test_a_rollback_leaves_a_manifest_it_did_not_write(tmp_path, monkeypatch, capsys, since):
    h, other, a, shared = tmp_path / "h", tmp_path / "other-h", tmp_path / "nm-a", tmp_path / "nm-shared"
    install_host(extension_id="a" * 32, h=h, python=Path(sys.executable), browsers=(), extra_dirs=[a],
                 launch=["/usr/bin/true"])
    killed = subprocess.run([sys.executable, "-c", _KILLED_INSTALL, str(h), str(shared), "new manifest written"],
                            capture_output=True)
    assert killed.returncode == -9, killed.stderr  # the journal says h wrote shared's manifest, new
    theirs = shared / f"{HOST_NAME}.json"
    install_host(extension_id="c" * 32, h=other, python=Path(sys.executable), browsers=(), extra_dirs=[shared],
                 launch=["/usr/bin/true"])
    assert json.loads(theirs.read_text())["path"] == str(other / "bin" / "mib-relay")
    before = _tree(h, h / "bin", a, shared)
    if since == "it cannot be read":
        theirs.chmod(0)
    monkeypatch.setenv("MIB_HOME", str(h))
    capsys.readouterr()
    try:
        rc = ih.main(["uninstall", "--browser", "none", "--extra-dir", str(tmp_path / "nm-none")])
    finally:
        if theirs.exists():
            theirs.chmod(0o644)
    err = capsys.readouterr().err
    assert theirs.exists() and _tree(shared)[theirs] == before[theirs], "the other data folder's manifest went"
    if since == "another data folder installed there":
        assert rc == 0, err
        assert f"kept {theirs}" in err
        assert not (h / "install.journal").exists()
    else:  # whose it is cannot be told: nothing is changed
        assert rc == 1 and str(theirs) in err and "nothing was changed" in err, err
        assert _tree(h, h / "bin", a, shared) == before


@pytest.mark.parametrize("then", ["the install goes through", "a later write fails"])
def test_a_file_that_already_has_the_chosen_original_name_is_not_taken_for_the_original(tmp_path, monkeypatch, then):
    h, a = tmp_path / "h", tmp_path / "nm-a"
    install_host(extension_id="a" * 32, h=h, python=Path(sys.executable), browsers=(), extra_dirs=[a],
                 launch=["/usr/bin/true"])
    wrapper, manifest = h / "bin" / "mib-relay", a / f"{HOST_NAME}.json"
    decoys = [wrapper.parent / ".mib-relay.000000000000.orig", a / f".{HOST_NAME}.json.000000000000.orig"]
    for d in decoys:
        d.write_text("not an original of this run\n")
    before = _snapshot(wrapper, manifest, *decoys)
    real_token = ih.secrets.token_hex
    calls = []

    def token_hex(n):  # the first two names drawn are the decoys' (1 in 2**48 each, in real life)
        calls.append(n)
        return "000000000000" if len(calls) <= 2 else real_token(n)

    monkeypatch.setattr(ih.secrets, "token_hex", token_hex)
    if then == "a later write fails":
        _fail_writing(monkeypatch, "relay.json")
        with pytest.raises(OSError, match="No space left"):
            install_host(extension_id="b" * 32, h=h, python=Path(sys.executable), browsers=(), extra_dirs=[a],
                         launch=["/usr/bin/true"])
        assert _snapshot(wrapper, manifest, *decoys) == before  # the originals are back, the decoys untouched
    else:
        install_host(extension_id="b" * 32, h=h, python=Path(sys.executable), browsers=(), extra_dirs=[a],
                     launch=["/usr/bin/true"])
        assert json.loads(manifest.read_text())["allowed_origins"] == [f"chrome-extension://{'b' * 32}/"]
        assert _snapshot(*decoys) == {d: before[d] for d in decoys}
    left = sorted(p.name for d in (h / "bin", a) for p in d.iterdir() if p.name.endswith(".orig"))
    assert left == sorted(d.name for d in decoys)
    assert not (h / "install.journal").exists()


def test_a_name_taken_between_choosing_it_and_the_move_is_not_taken_for_the_original(tmp_path, monkeypatch):
    h, a = tmp_path / "h", tmp_path / "nm-a"
    install_host(extension_id="a" * 32, h=h, python=Path(sys.executable), browsers=(), extra_dirs=[a],
                 launch=["/usr/bin/true"])
    wrapper = h / "bin" / "mib-relay"
    before = _snapshot(wrapper)
    real_move_aside = ih._Undo._move_aside
    taken = []

    def move_aside(path, aside):
        if not taken:  # another process takes the name just before the rename
            aside.write_text("not an original of this run\n")
            taken.append(aside)
        return real_move_aside(path, aside)

    monkeypatch.setattr(ih._Undo, "_move_aside", staticmethod(move_aside))
    with pytest.raises(FileExistsError):
        install_host(extension_id="b" * 32, h=h, python=Path(sys.executable), browsers=(), extra_dirs=[a],
                     launch=["/usr/bin/true"])
    assert _snapshot(wrapper) == before
    assert taken[0].read_text() == "not an original of this run\n"
    assert not (h / "install.journal").exists()


def test_scratch_files_in_a_shared_folder_are_removed_only_when_they_are_this_installs(tmp_path, monkeypatch,
                                                                                      capsys):
    h, other, a, shared = tmp_path / "h", tmp_path / "other-h", tmp_path / "nm-a", tmp_path / "nm-shared"
    install_host(extension_id="a" * 32, h=h, python=Path(sys.executable), browsers=(), extra_dirs=[a],
                 launch=["/usr/bin/true"])
    killed = subprocess.run([sys.executable, "-c", _KILLED_INSTALL, str(h), str(shared), "new manifest written"],
                            capture_output=True)
    assert killed.returncode == -9, killed.stderr  # the journal names shared as a folder this install wrote in
    mine = shared / f".{HOST_NAME}.json.abcd1234.tmp"
    mine.write_text(json.dumps({"name": HOST_NAME, "path": str(h / "bin" / "mib-relay")}))
    in_flight = shared / f".{HOST_NAME}.json.efgh5678.tmp"  # another data folder's install, mid-write
    in_flight.write_text(json.dumps({"name": HOST_NAME, "path": str(other / "bin" / "mib-relay")}))
    just_made = shared / f".{HOST_NAME}.json.ijkl9012.tmp"  # mkstemp done, nothing written yet: whose is unknown
    just_made.write_text("")
    monkeypatch.setenv("MIB_HOME", str(h))
    capsys.readouterr()
    rc = ih.main(["uninstall", "--browser", "none", "--extra-dir", str(tmp_path / "nm-none")])
    err = capsys.readouterr().err
    assert rc == 0, err
    assert not mine.exists() and str(mine) in err
    assert in_flight.exists() and just_made.exists()


_INSTALL_SAYING_EACH_LOCK = r"""
import contextlib, sys
from pathlib import Path
from memex_in_browser import install_host as ih

real_holding = ih._holding


@contextlib.contextmanager
def holding(folder, *wait):
    print("holding", Path(folder), flush=True)  # about to wait for it
    with real_holding(folder, *wait):
        yield


ih._holding = holding
h, shared = Path(sys.argv[1]), Path(sys.argv[2])
ih.install_host(extension_id="c" * 32, h=h, python=Path(sys.executable), browsers=(), extra_dirs=[shared],
                launch=["/usr/bin/true"])
print("done", flush=True)
"""


@pytest.mark.parametrize("folder", ["a browser folder", "the first data folder's bin"])
def test_a_rollback_and_another_data_folders_install_take_turns_at_a_shared_folder(tmp_path, monkeypatch, capsys,
                                                                                   folder):
    h, other, a = tmp_path / "h", tmp_path / "other-h", tmp_path / "nm-a"
    shared = tmp_path / "nm-shared" if folder == "a browser folder" else h / "bin"
    install_host(extension_id="a" * 32, h=h, python=Path(sys.executable), browsers=(), extra_dirs=[a],
                 launch=["/usr/bin/true"])
    killed = subprocess.run([sys.executable, "-c", _KILLED_INSTALL, str(h), str(shared), "new manifest written"],
                            capture_output=True)
    assert killed.returncode == -9, killed.stderr  # shared's manifest is this install's, and is to be removed
    target = shared / f"{HOST_NAME}.json"
    real_written_here = ih._written_here
    seen, other_install = [], []

    def written_here(path, h_):
        owner = real_written_here(path, h_)
        if Path(path) == target:
            seen.append(owner)
        if len(seen) == 2 and not other_install:  # the removal's own check: another install starts right now
            p = subprocess.Popen([sys.executable, "-c", _INSTALL_SAYING_EACH_LOCK, str(other), str(shared)],
                                 stdout=subprocess.PIPE, text=True)
            other_install.append(p)
            for line in p.stdout:  # until it waits for the shared folder, or (with no such lock) is finished
                if line.split(" ", 1)[0] == "holding" and os.path.realpath(line.split(" ", 1)[1].strip()) \
                        == os.path.realpath(shared):
                    break
        return owner

    monkeypatch.setattr(ih, "_written_here", written_here)
    monkeypatch.setenv("MIB_HOME", str(h))
    rc = ih.main(["uninstall", "--browser", "none", "--extra-dir", str(tmp_path / "nm-none")])
    err = capsys.readouterr().err
    assert rc == 0, err
    assert seen == [True, True] and other_install
    assert other_install[0].wait(20) == 0
    assert json.loads(target.read_text())["path"] == str(other / "bin" / "mib-relay"), \
        "the other data folder's manifest, written between the check and the removal, was removed"


_HOLDING_UNTIL_GO = r"""
import sys, time
from pathlib import Path
from memex_in_browser import install_host as ih

go = Path(sys.argv[1])
ih.SHARED_WAIT = float(sys.argv[2])
real_read_config = ih._read_config


def read_config(h):  # the first step with the data folder held: stay here until the other install holds its own
    print("holding the data folder", flush=True)
    while not go.exists():
        time.sleep(0.01)
    return real_read_config(h)


ih._read_config = read_config
sys.exit(ih.main(sys.argv[3:]))
"""


def test_two_installs_that_use_each_others_data_folder_do_not_wait_on_each_other_for_ever(tmp_path):
    h = tmp_path / "h"
    other = h / "bin"  # another data folder, which this one puts a manifest in, and which puts one in this one
    other.mkdir(parents=True)
    go = tmp_path / "go"

    def install(home, extra, wait):
        return subprocess.Popen(
            [sys.executable, "-c", _HOLDING_UNTIL_GO, str(go), wait, "install", "--extension-id", "c" * 32,
             "--browser", "none", "--extra-dir", str(extra), "--launch-json", '["/usr/bin/true"]'],
            env={**os.environ, "MIB_HOME": str(home)}, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)

    first, second = install(h, other, "1"), install(other, h, "30")  # the first gives up first
    try:
        for p in (first, second):
            assert p.stdout.readline() == "holding the data folder\n", p.stderr.read()
        go.touch()
        try:
            _, first_err = first.communicate(timeout=20)
            _, second_err = second.communicate(timeout=20)
        except subprocess.TimeoutExpired:
            pytest.fail("each install waited for ever for the other's data folder")
    finally:
        first.kill()
        second.kill()
    assert first.returncode == 1 and f"'{other}'" in first_err, first_err
    assert second.returncode == 0, second_err
    assert json.loads((h / f"{HOST_NAME}.json").read_text())["path"] == str(other / "bin" / "mib-relay")
    # The one that gave up is put back as it was: no wrapper, manifest, record or relay.json of its own.
    assert sorted(p.name for p in other.iterdir()) == ["bin", "relay.json"]
    assert sorted(p.name for p in h.iterdir()) == ["bin", f"{HOST_NAME}.json"]


def test_a_manifest_folder_that_stays_held_ends_the_install_like_any_other_write_error(tmp_path, monkeypatch):
    h, first, a, shared = tmp_path / "h", tmp_path / "first-h", tmp_path / "nm-a", tmp_path / "nm-shared"
    shared.mkdir()
    monkeypatch.setattr(ih, "SHARED_WAIT", 0.2)
    held = os.open(shared, os.O_RDONLY)  # another data folder's install, holding it for longer than the wait
    fcntl.flock(held, fcntl.LOCK_EX)
    try:
        with pytest.raises(TimeoutError) as e:  # nothing written to a manifest folder yet: rolled back
            install_host(extension_id="a" * 32, h=first, python=Path(sys.executable), browsers=(),
                         extra_dirs=[shared], launch=["/usr/bin/true"])
        assert e.value.filename == str(shared)
        assert sorted(p.relative_to(first).as_posix() for p in first.rglob("*")) == ["bin"]
        with pytest.raises(TimeoutError) as e:  # a manifest already written: kept, and recorded in relay.json
            install_host(extension_id="a" * 32, h=h, python=Path(sys.executable), browsers=(),
                         extra_dirs=[a, shared], launch=["/usr/bin/true"])
        assert e.value.filename == str(shared)
        assert not list(shared.iterdir())
    finally:
        os.close(held)
    assert json.loads((h / "relay.json").read_text())["manifests"] == [str(a / f"{HOST_NAME}.json")]
    assert (a / f"{HOST_NAME}.json").exists() and (h / "bin" / "mib-relay").exists()
    assert not (h / "install.journal").exists()


_INSTALL_FOR = r"""
import sys
from pathlib import Path
from memex_in_browser import install_host as ih

ih.install_host(extension_id="c" * 32, h=Path(sys.argv[1]), python=Path(sys.executable), browsers=(),
                extra_dirs=[Path(sys.argv[2])], launch=["/usr/bin/true"])
"""


@pytest.mark.parametrize("before", ["nothing there", "an earlier manifest there"])
def test_a_failed_install_does_not_put_back_over_another_data_folders_manifest(tmp_path, monkeypatch, before):
    h, other, third, shared = tmp_path / "h", tmp_path / "other-h", tmp_path / "third-h", tmp_path / "nm-shared"
    if before == "an earlier manifest there":
        install_host(extension_id="d" * 32, h=third, python=Path(sys.executable), browsers=(), extra_dirs=[shared],
                     launch=["/usr/bin/true"])
    target = shared / f"{HOST_NAME}.json"
    real_write = ih._write

    def write(path, text, mode):
        if Path(path).name == "relay.json" and Path(path).parent == h:
            # The manifest is written and its folder free again: another data folder installs there, then this
            # install's last write fails.
            done = subprocess.run([sys.executable, "-c", _INSTALL_FOR, str(other), str(shared)], capture_output=True)
            assert done.returncode == 0, done.stderr
            raise OSError(28, "No space left on device (for the test)", str(path))
        return real_write(path, text, mode)

    monkeypatch.setattr(ih, "_write", write)
    with pytest.raises(OSError):
        install_host(extension_id="a" * 32, h=h, python=Path(sys.executable), browsers=(), extra_dirs=[shared],
                     launch=["/usr/bin/true"])
    assert json.loads(target.read_text())["path"] == str(other / "bin" / "mib-relay")
    assert not list(shared.glob(".*.orig")) and not (h / "install.journal").exists()


def test_a_recovery_does_not_put_back_over_another_data_folders_manifest(tmp_path, monkeypatch, capsys):
    h, other, a, shared = tmp_path / "h", tmp_path / "other-h", tmp_path / "nm-a", tmp_path / "nm-shared"
    install_host(extension_id="a" * 32, h=h, python=Path(sys.executable), browsers=(), extra_dirs=[a, shared],
                 launch=["/usr/bin/true"])
    killed = subprocess.run([sys.executable, "-c", _KILLED_SETTING_ASIDE_THE_SECOND, str(h), str(shared), str(a),
                             str(shared)], capture_output=True)
    assert killed.returncode == -9, killed.stderr  # shared's manifest set aside, then killed
    done = subprocess.run([sys.executable, "-c", _INSTALL_FOR, str(other), str(shared)], capture_output=True)
    assert done.returncode == 0, done.stderr
    target = shared / f"{HOST_NAME}.json"
    monkeypatch.setenv("MIB_HOME", str(h))
    capsys.readouterr()
    rc = ih.main(["uninstall", "--browser", "none", "--extra-dir", str(tmp_path / "nm-none")])
    err = capsys.readouterr().err
    assert rc == 0, err
    assert json.loads(target.read_text())["path"] == str(other / "bin" / "mib-relay"), err
    assert f"kept {target}" in err
    assert not list(shared.glob(".*.orig")) and not (h / "install.journal").exists()


def test_a_put_back_over_a_file_whose_owner_cannot_be_told_changes_nothing(tmp_path, monkeypatch, capsys):
    h, a, shared = tmp_path / "h", tmp_path / "nm-a", tmp_path / "nm-shared"
    install_host(extension_id="a" * 32, h=h, python=Path(sys.executable), browsers=(), extra_dirs=[a, shared],
                 launch=["/usr/bin/true"])
    killed = subprocess.run([sys.executable, "-c", _KILLED_SETTING_ASIDE_THE_SECOND, str(h), str(shared), str(a),
                             str(shared)], capture_output=True)
    assert killed.returncode == -9, killed.stderr
    target = shared / f"{HOST_NAME}.json"
    target.write_text("not a manifest\n")  # something wrote there since; whose it is cannot be told
    before = _tree(h, h / "bin", a, shared)
    monkeypatch.setenv("MIB_HOME", str(h))
    capsys.readouterr()
    rc = ih.main(["uninstall", "--browser", "none", "--extra-dir", str(tmp_path / "nm-none")])
    err = capsys.readouterr().err
    assert rc == 1 and str(target) in err and "nothing was changed" in err, err
    assert _tree(h, h / "bin", a, shared) == before
