import json
import os
import subprocess
import sys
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
    assert json.loads((h / "relay.json").read_text()) == {"launch": ["false"]}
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
