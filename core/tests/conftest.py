import os
import time

import pytest


@pytest.fixture(autouse=True)
def utc_local_time(monkeypatch):
    """Day differences use the local calendar; pin it so results do not depend on the machine."""
    monkeypatch.setenv("TZ", "UTC")
    time.tzset()
    yield
    monkeypatch.undo()
    time.tzset()


def set_local_tz(monkeypatch, name: str) -> None:
    monkeypatch.setenv("TZ", name)
    time.tzset()
