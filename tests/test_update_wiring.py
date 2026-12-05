"""The update check and install as the app and its settings expose them."""
from __future__ import annotations

import time

from shaker.settings import Settings
from shaker.updates import Release


def release(tag="v9.0.0"):
    return Release(tag.lstrip("v"), tag, "https://example.test/notes",
                   f"https://github.com/poxin13/sc-shaker/archive/refs/tags/{tag}.zip")


def make_app(tmp_path, monkeypatch, kind="installer", found=None):
    from shaker import app as app_mod
    monkeypatch.setattr(app_mod, "install_kind", lambda *a, **k: kind)
    data = tmp_path / "data"
    data.mkdir()
    app = app_mod.App(data)
    app.updates._release = found
    return app


def wait_until(predicate, seconds=5.0):
    deadline = time.monotonic() + seconds
    while not predicate() and time.monotonic() < deadline:
        time.sleep(0.01)


def test_update_info_reports_when_it_can_apply(tmp_path, monkeypatch):
    app = make_app(tmp_path, monkeypatch, found=release())
    info = app.update_info()
    assert info["available"] == {"version": "9.0.0", "notes_url": "https://example.test/notes"}
    assert info["can_apply"] and info["reason"] is None and info["install"] == "installer"
    app.service._clients = 1
    info = app.update_info()
    assert not info["can_apply"] and "Close Star Citizen" in info["reason"]


def test_update_info_for_a_git_clone(tmp_path, monkeypatch):
    app = make_app(tmp_path, monkeypatch, kind="git", found=release())
    info = app.update_info()
    assert not info["can_apply"] and "git pull" in info["reason"]
    assert app.start_update() == info["reason"]
    assert app.checks()["update"]["install"] == "git"


def test_no_update_available(tmp_path, monkeypatch):
    app = make_app(tmp_path, monkeypatch)
    assert app.update_info()["available"] is None
    assert app.start_update() == "no update is available"


def test_start_update_installs_then_quits(tmp_path, monkeypatch):
    app = make_app(tmp_path, monkeypatch, found=release())
    calls = []
    monkeypatch.setattr("shaker.updates.apply_update",
                        lambda rel, home: calls.append((rel.version, home)))
    monkeypatch.setattr(app, "stop", lambda: calls.append("stop"))
    quit_called = []
    app.quit_callback = lambda: quit_called.append(1)
    assert app.start_update() is None
    wait_until(lambda: quit_called)
    assert calls == [("9.0.0", tmp_path), "stop"]


def test_failed_update_is_reported_and_app_keeps_running(tmp_path, monkeypatch):
    app = make_app(tmp_path, monkeypatch, found=release())

    def boom(rel, home):
        raise RuntimeError("pip failed")
    monkeypatch.setattr("shaker.updates.apply_update", boom)
    quit_called = []
    app.quit_callback = lambda: quit_called.append(1)
    assert app.start_update() is None
    wait_until(lambda: not app.update_info()["applying"])
    assert "pip failed" in app.update_info()["error"]
    assert not quit_called


def test_request_quit_stops_then_calls_back(tmp_path, monkeypatch):
    app = make_app(tmp_path, monkeypatch)
    order = []
    monkeypatch.setattr(app, "stop", lambda: order.append("stop"))
    app.request_quit()                                  # no callback set: fine
    app.quit_callback = lambda: order.append("callback")
    app.request_quit()
    assert order == ["stop", "stop", "callback"]


def test_check_updates_setting_is_a_bool(tmp_path):
    s = Settings(tmp_path / "shaker.json")
    assert s.data["check_updates"] is True
    s.update({"check_updates": 0})
    assert s.data["check_updates"] is False
    s.update({"check_updates": "yes"})
    assert s.data["check_updates"] is True
