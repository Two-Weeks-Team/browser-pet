import stat

import pytest

from memex_in_browser.paths import PathTooLong, device_id, home, logs_dir, socket_path


def test_device_id_stable(tmp_path):
    assert device_id(tmp_path) == device_id(tmp_path) and len(device_id(tmp_path)) == 32


def test_socket_path_too_long(tmp_path):
    with pytest.raises(PathTooLong):
        socket_path(tmp_path / ("x" * 120))


def test_home_from_env_is_0700(tmp_path, monkeypatch):
    target = tmp_path / "mib"
    monkeypatch.setenv("MIB_HOME", str(target))
    assert home() == target
    assert stat.S_IMODE(target.stat().st_mode) == 0o700


def test_logs_dir_is_0700(tmp_path):
    d = logs_dir(tmp_path)
    assert d.is_dir() and stat.S_IMODE(d.stat().st_mode) == 0o700
