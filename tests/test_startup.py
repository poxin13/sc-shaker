"""Start with Windows: the shortcut in the Startup folder."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest
from conftest import wait_started

from shaker import startup

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows shortcuts")


def read_link(link: Path) -> dict[str, str]:
    """Target, arguments, working folder, icon and window style of a .lnk."""
    script = ("[Console]::OutputEncoding=[Text.Encoding]::UTF8;"
              "$s=(New-Object -ComObject WScript.Shell).CreateShortcut($env:LNK);"
              "$s.TargetPath;$s.Arguments;$s.WorkingDirectory;$s.IconLocation;$s.WindowStyle")
    out = subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
        env={**os.environ, "LNK": str(link)},
        capture_output=True, text=True, encoding="utf8", creationflags=0x08000000,
        check=True).stdout.splitlines()
    return dict(zip(("target", "args", "workdir", "icon", "style"), out))


def installer_layout(root: Path) -> tuple[Path, Path]:
    home = root / "Ünï Shaker home"
    code = home / "app" / "0.2.0"
    code.mkdir(parents=True)
    (home / "launch.pyw").write_text("")
    return home, code


def test_launch_target(tmp_path):
    home, code = installer_layout(tmp_path)
    exe, args, workdir, icon = startup.launch_target(code, home)
    assert exe == home / "python" / "pythonw.exe"
    assert args == f'-E -s "{home / "launch.pyw"}"' and " " in args and "Ü" in args
    assert workdir == home
    assert icon == home / "shaker.ico"           # outlives the version folders
    git = tmp_path / "clone"
    assert startup.launch_target(git, tmp_path / "home") == (
        git / "run-shaker.bat", "", git, git / "shaker" / "static" / "shaker.ico")


def test_startup_round_trip(tmp_path):
    folder = tmp_path / "Startup"
    assert not startup.is_enabled(folder)
    startup.set_enabled(True, folder=folder)
    assert (folder / "SC Shaker.lnk").exists() and startup.is_enabled(folder)
    startup.set_enabled(True, folder=folder)           # idempotent
    startup.set_enabled(False, folder=folder)
    assert not (folder / "SC Shaker.lnk").exists() and not startup.is_enabled(folder)
    startup.set_enabled(False, folder=folder)          # nothing to remove


def test_shortcut_with_apostrophe_in_the_path(tmp_path, monkeypatch):
    home, code = installer_layout(tmp_path / "O'Brien's")
    monkeypatch.setenv("SC_SHAKER_HOME", str(home))
    monkeypatch.setattr(startup, "CODE_ROOT", code)
    folder = tmp_path / "Startup"
    startup.set_enabled(True, folder=folder)
    link = read_link(folder / "SC Shaker.lnk")
    assert Path(link["target"]) == home / "python" / "pythonw.exe"
    assert link["args"] == f'-E -s "{home / "launch.pyw"}"'
    assert Path(link["workdir"]) == home
    assert link["icon"] == f"{home / 'shaker.ico'},0"
    assert link["style"] == "7"                        # minimised


def test_startup_shortcut_starts_the_launcher_for_real(tmp_path, monkeypatch, launch_home):
    home, code = installer_layout(tmp_path / "O'Brien's")
    launch_home(home)
    monkeypatch.setenv("SC_SHAKER_HOME", str(home))
    monkeypatch.setattr(startup, "CODE_ROOT", code)
    folder = tmp_path / "Startup"
    startup.set_enabled(True, folder=folder)
    os.startfile(folder / "SC Shaker.lnk")             # as Windows does at sign-in
    started = wait_started(home)
    assert started["argv"] == [] and Path(started["cwd"]) == home
    assert started["ignore_environment"] and started["no_user_site"]


# -- the app and its web API --------------------------------------------------

def serve_app(tmp_path, monkeypatch):
    import json
    import urllib.request

    from shaker import app as app_mod
    from shaker import web
    data = tmp_path / "data"
    data.mkdir()
    folder = tmp_path / "Startup"
    # Never touch the real Startup folder.
    monkeypatch.setattr(startup, "startup_folder", lambda: folder)
    app = app_mod.App(data)
    httpd = web.serve(app, "127.0.0.1", 0)
    port = httpd.server_address[1]

    def post(path, body):
        req = urllib.request.Request(f"http://127.0.0.1:{port}{path}",
                                     json.dumps(body).encode(),
                                     {"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=10) as r:
            return json.load(r)
    return app, httpd, folder, post


def test_checks_and_api_follow_the_shortcut(tmp_path, monkeypatch):
    app, httpd, folder, post = serve_app(tmp_path, monkeypatch)
    try:
        assert app.checks()["startup"] is False
        assert post("/api/startup", {"on": True})["startup"] is True
        assert (folder / "SC Shaker.lnk").exists() and app.checks()["startup"] is True
        assert post("/api/startup", {"on": False})["startup"] is False
        assert not (folder / "SC Shaker.lnk").exists()
    finally:
        httpd.shutdown()


def test_api_quit_replies_then_requests_quit(tmp_path, monkeypatch):
    import threading
    app, httpd, _, post = serve_app(tmp_path, monkeypatch)
    quit_called = threading.Event()
    monkeypatch.setattr(app, "request_quit", quit_called.set)
    try:
        assert post("/api/quit", {}) == {"ok": True}
        assert quit_called.wait(5)
    finally:
        httpd.shutdown()
