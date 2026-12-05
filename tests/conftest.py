"""Shared fixtures."""
from __future__ import annotations

import pytest


@pytest.fixture
def home(tmp_path, monkeypatch):
    """An isolated install home (SC_SHAKER_HOME) for the test."""
    monkeypatch.setenv("SC_SHAKER_HOME", str(tmp_path))
    return tmp_path
