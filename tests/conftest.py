"""Shared fixtures."""
from __future__ import annotations

import json
import shutil
import sys
import time
from pathlib import Path

import pytest

from rig import rig  # noqa: F401

# A launch.pyw that only records how it was started, then ends.
RECORDER = """\
import json, os, sys
from pathlib import Path
here = Path(__file__).resolve().parent
facts = {"argv": sys.argv[1:], "cwd": os.getcwd(), "executable": sys.executable,
         "ignore_environment": sys.flags.ignore_environment,
         "no_user_site": sys.flags.no_user_site}
(here / "started.tmp").write_text(json.dumps(facts), encoding="utf8")
os.replace(here / "started.tmp", here / "started.json")
"""


def pytest_configure(config):
    config.addinivalue_line(
        "markers", "slow: installs real packages from the internet (minutes); "
                   "skip with -m 'not slow'")


@pytest.fixture
def home(tmp_path, monkeypatch):
    """An isolated install home (SC_SHAKER_HOME) for the test."""
    monkeypatch.setenv("SC_SHAKER_HOME", str(tmp_path))
    return tmp_path


def stand_in_python(home: Path) -> Path:
    """Give `home` a python\\python.exe and pythonw.exe that run the test
    interpreter (its venv launcher, with a pyvenv.cfg beside the folder), so a
    command line meant for the private Python runs for real. Standard library
    only: the stand-in has no site-packages. Returns the python folder."""
    scripts = Path(sys.executable).parent
    cfg = Path(sys.prefix) / "pyvenv.cfg"
    if sys.prefix == sys.base_prefix or not cfg.is_file() \
            or not (scripts / "pythonw.exe").is_file():
        pytest.skip("needs the tests to run from a virtual environment")
    folder = home / "python"
    folder.mkdir(parents=True, exist_ok=True)
    for name in ("python.exe", "pythonw.exe"):
        shutil.copy2(scripts / name, folder / name)
    shutil.copy2(cfg, home / "pyvenv.cfg")
    return folder


@pytest.fixture
def launch_home():
    """Make an install folder whose launch.pyw only records how it was started
    (in started.json) and whose private Python is a stand-in: the product's
    own launch command lines run for real without starting the app."""
    def make(home: Path) -> Path:
        stand_in_python(home)
        (home / "launch.pyw").write_text(RECORDER, encoding="utf8")
        return home
    return make


def wait_started(home: Path, seconds: float = 30.0) -> dict:
    """What the recording launch.pyw in `home` saw, once it has run."""
    done = home / "started.json"
    deadline = time.monotonic() + seconds
    while not done.exists():
        assert time.monotonic() < deadline, "launch.pyw was never started"
        time.sleep(0.1)
    return json.loads(done.read_text(encoding="utf8"))
