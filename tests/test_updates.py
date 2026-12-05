"""Release lookup, the daily check, and installing a release side by side."""
from __future__ import annotations

import importlib.util
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.error
import zipfile
from pathlib import Path

import pytest
from conftest import wait_started

from shaker import updates
from shaker.updates import Release, UpdateChecker, apply_update, is_newer

HOUR = 3600.0


def release(tag="v0.3.0"):
    return Release(version=tag.lstrip("v"), tag=tag, notes_url="https://example.test/notes",
                   zip_url=f"https://github.com/{updates.REPO}/archive/refs/tags/{tag}.zip")


def test_versions():
    assert is_newer("v0.10.0", "0.9.1")
    assert not is_newer("v0.2.0", "0.2.0")
    assert not is_newer("garbage", "0.2.0")
    assert not is_newer("0.3.0", "garbage")
    assert updates.parse_version("v0.2.0") == (0, 2, 0)
    assert updates.parse_version("0.2") == (0, 2)
    assert updates.parse_version("0.2.0-beta") is None


class Clock:
    def __init__(self):
        self.t = 1_000_000.0

    def __call__(self):
        return self.t


def counting_fetch(result):
    calls = []

    def fetch():
        calls.append(1)
        return result
    fetch.calls = calls
    return fetch


def test_checker_daily(tmp_path):
    clock, fetch = Clock(), counting_fetch(release())
    checker = UpdateChecker(tmp_path, "0.2.0", fetch=fetch, now=clock)
    checker.maybe_check(False)
    assert not fetch.calls
    checker.maybe_check(True)
    assert len(fetch.calls) == 1
    assert checker.available.version == "0.3.0"
    clock.t += 23 * HOUR
    checker.maybe_check(True)
    assert len(fetch.calls) == 1
    clock.t += 2 * HOUR
    checker.maybe_check(True)
    assert len(fetch.calls) == 2
    # a new process remembers the last check
    again = UpdateChecker(tmp_path, "0.2.0", fetch=fetch, now=clock)
    again.maybe_check(True)
    assert len(fetch.calls) == 2
    assert again.available.version == "0.3.0"


def test_checker_ignores_a_release_that_is_not_newer(tmp_path):
    checker = UpdateChecker(tmp_path, "0.3.0", fetch=counting_fetch(release()), now=Clock())
    checker.maybe_check(True)
    assert checker.available is None


def test_checker_survives_offline(tmp_path):
    clock, fetch = Clock(), counting_fetch(None)
    checker = UpdateChecker(tmp_path, "0.2.0", fetch=fetch, now=clock)
    checker.maybe_check(True)
    assert checker.available is None
    checker.maybe_check(True)
    assert len(fetch.calls) == 1
    clock.t += 25 * HOUR
    checker.maybe_check(True)
    assert len(fetch.calls) == 2


def test_checker_survives_a_broken_state_file(tmp_path):
    (tmp_path / "update.json").write_text("{nope", encoding="utf8")
    checker = UpdateChecker(tmp_path, "0.2.0", fetch=counting_fetch(release()), now=Clock())
    checker.maybe_check(True)
    assert checker.available.version == "0.3.0"


def test_check_now_ignores_the_daily_limit(tmp_path):
    fetch = counting_fetch(release())
    checker = UpdateChecker(tmp_path, "0.2.0", fetch=fetch, now=Clock())
    checker.maybe_check(True)
    checker.check_now()
    assert len(fetch.calls) == 2


class Resp:
    def __init__(self, body: str):
        self.body = body.encode()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read(self):
        return self.body


def test_fetch_latest_parses_github_json(monkeypatch):
    body = json.dumps({"tag_name": "v0.3.0",
                       "html_url": "https://github.com/poxin13/sc-shaker/releases/tag/v0.3.0"})
    seen = {}

    def fake_urlopen(req, timeout):
        seen["url"], seen["ua"] = req.full_url, req.get_header("User-agent")
        return Resp(body)
    monkeypatch.setattr(updates.urllib.request, "urlopen", fake_urlopen)
    got = updates.fetch_latest()
    assert got.version == "0.3.0" and got.tag == "v0.3.0"
    assert got.zip_url == "https://github.com/poxin13/sc-shaker/archive/refs/tags/v0.3.0.zip"
    assert got.notes_url.endswith("/releases/tag/v0.3.0")
    assert seen["url"] == "https://api.github.com/repos/poxin13/sc-shaker/releases/latest"
    assert seen["ua"].startswith("sc-shaker/")


def test_fetch_latest_is_quiet_on_404_and_garbage(monkeypatch):
    def not_found(req, timeout):
        raise urllib.error.HTTPError(req.full_url, 404, "Not Found", {}, None)
    monkeypatch.setattr(updates.urllib.request, "urlopen", not_found)
    assert updates.fetch_latest() is None
    monkeypatch.setattr(updates.urllib.request, "urlopen",
                        lambda req, timeout: Resp('{"tag_name": "nightly"}'))
    assert updates.fetch_latest() is None


# -- apply_update ----------------------------------------------------------

def github_zip(path: Path, top="sc-shaker-0.3.0", extra=()):
    with zipfile.ZipFile(path, "w") as z:
        z.writestr(f"{top}/", "")
        z.writestr(f"{top}/shaker/__init__.py", '__version__ = "0.3.0"\n')
        z.writestr(f"{top}/shaker/requirements.txt", "numpy\n")
        for name in extra:
            z.writestr(name, "x")
    return path


def make_home(tmp_path, versions=("0.0.9", "0.1.0", "0.2.0"), current="0.2.0"):
    home = tmp_path / "home"
    for v in versions:
        (home / "app" / v).mkdir(parents=True)
        (home / "app" / v / "marker.txt").write_text(v)
    (home / "app" / "current.txt").write_text(current)
    return home


class Fakes:
    def __init__(self, zip_path, fail_install=False):
        self.zip_path, self.fail_install = zip_path, fail_install
        self.installed, self.launched = [], []

    def download(self, url, dest):
        shutil.copy(self.zip_path, dest)

    def install(self, python, app_dir):
        self.installed.append((python, Path(app_dir)))
        assert (Path(app_dir) / "shaker" / "requirements.txt").exists()
        assert Path(app_dir).name == "0.3.0.partial"
        if self.fail_install:
            raise RuntimeError("pip failed")

    def launch(self, home, after_pid):
        self.launched.append((home, after_pid))
        assert (home / "app" / "current.txt").read_text() == "0.3.0"


def run_apply(home, fakes, rel=None):
    apply_update(rel or release(), home, download=fakes.download,
                 install_requirements=fakes.install, launch=fakes.launch)


def test_apply_update_layout(tmp_path):
    home = make_home(tmp_path)
    fakes = Fakes(github_zip(tmp_path / "gh.zip"))
    run_apply(home, fakes)
    assert (home / "app" / "0.3.0" / "shaker" / "__init__.py").exists()
    assert not (home / "app" / "0.3.0" / "sc-shaker-0.3.0").exists()
    assert (home / "app" / "current.txt").read_text().strip() == "0.3.0"
    assert fakes.launched == [(home, os.getpid())]
    assert len(fakes.installed) == 1
    assert (home / "app" / "0.2.0").is_dir()           # the previous one stays
    assert not (home / "app" / "0.1.0").exists()
    assert not (home / "app" / "0.0.9").exists()
    assert not list((home / "app").glob("*.partial"))


def test_apply_update_failure_keeps_current(tmp_path):
    home = make_home(tmp_path)
    fakes = Fakes(github_zip(tmp_path / "gh.zip"), fail_install=True)
    with pytest.raises(RuntimeError):
        run_apply(home, fakes)
    assert (home / "app" / "current.txt").read_text() == "0.2.0"
    assert not (home / "app" / "0.3.0").exists()
    assert not (home / "app" / "0.3.0.partial").exists()
    assert (home / "app" / "0.1.0").is_dir()           # nothing pruned
    assert not fakes.launched


def test_apply_update_refuses_zip_members_that_escape(tmp_path):
    home = make_home(tmp_path)
    fakes = Fakes(github_zip(tmp_path / "gh.zip", extra=["sc-shaker-0.3.0/../../evil.txt"]))
    with pytest.raises(ValueError):
        run_apply(home, fakes)
    assert not (home / "evil.txt").exists() and not (home / "app" / "evil.txt").exists()
    assert (home / "app" / "current.txt").read_text() == "0.2.0"
    assert not (home / "app" / "0.3.0.partial").exists()


def test_launch_launcher_starts_it_for_real(tmp_path, launch_home):
    home = launch_home(tmp_path / "Ünï's home")
    updates.launch_launcher(home, after_pid=4242)
    started = wait_started(home)
    assert started["argv"] == ["--after-pid", "4242"]
    assert Path(started["cwd"]) == home
    assert started["ignore_environment"] and started["no_user_site"]
    assert Path(started["executable"]) == home / "python" / "pythonw.exe"


def test_pip_install_runs_pip_for_real(tmp_path):
    """The updater's pip command line, with the test Python and a requirement
    it already has (so nothing is downloaded or changed)."""
    app_dir = tmp_path / "0.3.0.partial"
    (app_dir / "shaker").mkdir(parents=True)
    (app_dir / "shaker" / "requirements.txt").write_text("pytest\n", encoding="utf8")
    updates.pip_install(Path(sys.executable), app_dir)


def test_pip_failure_keeps_pips_last_words(tmp_path, caplog):
    app_dir = tmp_path / "0.3.0.partial"
    (app_dir / "shaker").mkdir(parents=True)
    (app_dir / "shaker" / "requirements.txt").write_text("not a requirement!\n",
                                                         encoding="utf8")
    with caplog.at_level("WARNING", logger="shaker.updates"), \
            pytest.raises(updates.UpdateError) as err:
        updates.pip_install(Path(sys.executable), app_dir)
    assert "not a requirement!" in str(err.value)          # pip's own words
    assert "not a requirement!" in caplog.text
    message = updates.failure_message(err.value)
    assert message.startswith("Could not install the Python packages (")
    assert message.endswith("or run the installer again.")


def test_pip_gives_up_after_ten_minutes(tmp_path, monkeypatch):
    seen = {}

    def slow(cmd, **kw):
        seen.update(kw)
        raise subprocess.TimeoutExpired(cmd, kw["timeout"])
    monkeypatch.setattr(updates.subprocess, "run", slow)
    with pytest.raises(updates.UpdateError) as err:
        updates.pip_install(Path(sys.executable), tmp_path)
    assert seen["timeout"] == 600
    assert "more than 10 minutes" in updates.failure_message(err.value)
    assert updates.failure_message(OSError("disk full")) == (
        "OSError: disk full. Press Update now to try again, or run the installer again.")


def test_apply_update_refuses_a_tag_that_is_not_a_version(tmp_path):
    home = make_home(tmp_path)
    fakes = Fakes(github_zip(tmp_path / "gh.zip"))
    with pytest.raises(ValueError):
        run_apply(home, fakes, Release("..", "v..", "", "https://example.test/x.zip"))
    assert not fakes.installed


# -- the launcher ----------------------------------------------------------

def load_launcher():
    path = Path(__file__).resolve().parent.parent / "installer" / "launch.pyw"
    spec = importlib.util.spec_from_file_location("launcher_under_test", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def fake_version(home: Path, version: str) -> Path:
    (home / "app" / version).mkdir(parents=True)
    (home / "app" / "current.txt").write_text(version + "\n")
    return home / "app" / version


def test_launcher_runs_the_current_version(tmp_path, monkeypatch):
    launcher = load_launcher()
    version = fake_version(tmp_path, "0.3.0")
    monkeypatch.delenv("SC_SHAKER_HOME", raising=False)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "path", list(sys.path))
    got = []
    code = launcher.main(["--port", "1234", "--no-tray"], home=tmp_path,
                         run=lambda argv: got.append(argv) or 0)
    assert code == 0
    assert got == [["--port", "1234", "--no-tray"]]
    assert os.environ["SC_SHAKER_HOME"] == str(tmp_path)
    assert Path.cwd() == version
    assert sys.path[0] == str(version)
    monkeypatch.delenv("SC_SHAKER_HOME")


def test_launcher_waits_for_the_old_process(tmp_path, monkeypatch):
    launcher = load_launcher()
    fake_version(tmp_path, "1.0.0")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "path", list(sys.path))
    waited = []
    monkeypatch.setattr(launcher, "wait_for_exit", lambda pid, timeout=20.0: waited.append(pid))
    launcher.main(["--after-pid", "4242", "--no-tray"], home=tmp_path, run=lambda argv: 0)
    assert waited == [4242]
    monkeypatch.delenv("SC_SHAKER_HOME", raising=False)


def test_wait_for_exit_returns_when_the_process_ends():
    launcher = load_launcher()
    done = subprocess.Popen([sys.executable, "-c", "pass"])
    done.wait()
    launcher.wait_for_exit(done.pid, timeout=5.0)        # already gone: returns at once
    sleeper = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    try:
        t0 = time.monotonic()
        launcher.wait_for_exit(sleeper.pid, timeout=0.5)  # still running: gives up
        assert 0.4 < time.monotonic() - t0 < 5
    finally:
        sleeper.kill()
        sleeper.wait()
