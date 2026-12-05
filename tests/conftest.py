"""Shared fixtures."""
from __future__ import annotations

import pytest


def pytest_configure(config):
    config.addinivalue_line(
        "markers", "slow: installs real packages from the internet (minutes); "
                   "skip with -m 'not slow'")


@pytest.fixture
def home(tmp_path, monkeypatch):
    """An isolated install home (SC_SHAKER_HOME) for the test."""
    monkeypatch.setenv("SC_SHAKER_HOME", str(tmp_path))
    return tmp_path
