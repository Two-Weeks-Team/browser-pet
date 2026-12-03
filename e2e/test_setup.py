"""The E2E fixture cleans up after itself even when setting up fails. No browser is started here."""

from __future__ import annotations

import subprocess

import pytest

import conftest


def test_a_core_that_never_gets_ready_is_stopped(monkeypatch, tmp_path):
    spawned = []
    real_popen = subprocess.Popen

    def fake_popen(*args, **kwargs):
        # Stands in for a core that starts but never listens.
        p = real_popen(["/bin/sleep", "30"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL)
        spawned.append(p)
        return p

    monkeypatch.setattr(conftest, "ARTIFACTS", tmp_path)
    monkeypatch.setattr(conftest, "wait", lambda pred, timeout, interval=0.1: None)  # readiness times out at once
    monkeypatch.setattr(conftest.subprocess, "Popen", fake_popen)
    try:
        with pytest.raises(AssertionError, match="core did not start"):
            next(conftest.env.__wrapped__())
        assert len(spawned) == 1
        assert spawned[0].poll() is not None, "the core process outlived the failed setup"
    finally:
        for p in spawned:
            if p.poll() is None:
                p.kill()
            p.wait(5)
