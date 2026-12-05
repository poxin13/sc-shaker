"""Connector checks and setup. Everything runs on a fake tree under tmp_path:
the real D-BOX folder is never touched and no UAC prompt is ever raised."""
from __future__ import annotations

import json
import subprocess
import sys
import time

import pytest

from shaker import connector
from shaker.cert import ensure_cert
from shaker.connector import SetupJob, main, run_apply, run_restore, status

PORT = 51666
DBOX_CONFIG = ("<Configuration><ReceiverIpAddress>127.0.0.1</ReceiverIpAddress>"
               "<ReceiverPort>61666</ReceiverPort>"
               "<CertificateCommonName>LiveMotionComm</CertificateCommonName>"
               "</Configuration>")
DBOX_CERT = b"dbox own certificate"


@pytest.fixture
def certs(tmp_path):
    d = tmp_path / "certs"
    ensure_cert(d)
    return d


@pytest.fixture
def tree(tmp_path):
    return tmp_path / "LiveMotion"


def install_dbox(tree, dll=True):
    c = tree / "LiveMotionConnector"
    c.mkdir(parents=True)
    if dll:
        (c / "dbxLive64.dll").write_bytes(b"not the real dll")
    (c / "LiveMotionConnector.config").write_text(DBOX_CONFIG, encoding="utf8")
    (c / "livemotion.crt").write_bytes(DBOX_CERT)


def dbox_star_citizen(tree):
    """The StarCitizen folder as HaptiSync Center (re-)creates it: no config."""
    sc = tree / "StarCitizen"
    sc.mkdir(parents=True)
    (sc / "dbxLive64.dll").write_bytes(b"not the real dll")
    (sc / "dbxInfo.xml").write_text("<dbxInfo/>", encoding="utf8")


def files(folder):
    return sorted(p.name for p in folder.iterdir())


def assert_dbox_back(tree):
    c = tree / "LiveMotionConnector"
    assert files(c) == ["LiveMotionConnector.config", "dbxLive64.dll", "livemotion.crt"]
    assert c.joinpath("LiveMotionConnector.config").read_text(encoding="utf8") == DBOX_CONFIG
    assert c.joinpath("livemotion.crt").read_bytes() == DBOX_CERT


def helper(*args, cwd=connector.CODE_ROOT):
    """`python -m shaker.connector ...` as a real process, from the code folder."""
    return subprocess.run([sys.executable, "-m", "shaker.connector", *map(str, args)],
                          cwd=cwd, capture_output=True, text=True, timeout=60)


def test_not_installed(tree, certs):
    s = status(PORT, certs / "livemotion.crt", tree)
    assert s.installed is False and s.points_here is False and s.dll_genuine is None


def test_points_here_after_apply(tree, certs):
    install_dbox(tree)
    ok, msg = run_apply(certs, PORT, livemotion=tree)
    assert ok, msg
    s = status(PORT, certs / "livemotion.crt", tree)
    assert s.installed and s.points_here is True
    assert [f.name for f in s.folders] == ["LiveMotionConnector", "StarCitizen"]
    assert all(f.ok(PORT) for f in s.folders)
    assert s.dll_genuine is False


def test_wrong_port_and_cert_mismatch(tree, certs):
    install_dbox(tree)
    assert run_apply(certs, PORT, livemotion=tree)[0]
    crt = certs / "livemotion.crt"
    cfg = tree / "StarCitizen" / "LiveMotionConnector.config"
    good = cfg.read_text(encoding="utf8")
    cfg.write_text(good.replace(str(PORT), "61666"), encoding="utf8")
    assert status(PORT, crt, tree).points_here is False
    cfg.write_text(good, encoding="utf8")
    assert status(PORT, crt, tree).points_here is True
    (tree / "LiveMotionConnector" / "livemotion.crt").write_bytes(b"other bytes")
    s = status(PORT, crt, tree)
    assert s.points_here is False
    assert s.folders[0].cert_matches is False and s.folders[1].cert_matches is True


def test_game_folder_without_the_dll_does_not_point_here(tree, certs):
    """The game loads the DLL from its own folder only. On 2026-12-05 D-BOX
    removed that copy; config and certificate were still SC Shaker's."""
    install_dbox(tree)
    dbox_star_citizen(tree)
    assert run_apply(certs, PORT, livemotion=tree)[0]
    (tree / "StarCitizen" / "dbxLive64.dll").unlink()
    s = status(PORT, certs / "livemotion.crt", tree)
    assert s.installed is True and s.points_here is False
    connector_folder, game = s.folders
    assert connector_folder.dll is True and game.dll is False
    assert game.aimed(PORT) and not game.ok(PORT)


def test_apply_puts_back_a_missing_game_dll(tree, certs):
    install_dbox(tree)
    dbox_star_citizen(tree)
    (tree / "StarCitizen" / "dbxLive64.dll").unlink()
    ok, msg = run_apply(certs, PORT, livemotion=tree)
    assert ok, msg
    game_dll = tree / "StarCitizen" / "dbxLive64.dll"
    assert game_dll.read_bytes() == (tree / "LiveMotionConnector" / "dbxLive64.dll").read_bytes()
    assert "dbxLive64.dll" in msg
    assert status(PORT, certs / "livemotion.crt", tree).points_here is True


def test_dbox_installed_later(tree, certs):
    crt = certs / "livemotion.crt"
    assert status(PORT, crt, tree).installed is False
    install_dbox(tree)
    assert status(PORT, crt, tree).installed is True


def test_helper_writes_result(tmp_path, tree, certs):
    install_dbox(tree)
    res = tmp_path / "res.json"
    args = ["apply", "--port", str(PORT), "--cert-dir", str(certs),
            "--result", str(res), "--livemotion", str(tree)]
    assert main(args) == 0
    assert json.loads(res.read_text(encoding="utf8"))["ok"] is True

    empty = tmp_path / "Empty"
    res2 = tmp_path / "res2.json"
    args[-1] = str(empty)
    args[-3] = str(res2)
    assert main(args) != 0
    data = json.loads(res2.read_text(encoding="utf8"))
    assert data["ok"] is False and data["message"]


# -- the helper as a real process --------------------------------------------

def test_module_run_applies_then_restores(tmp_path, tree, certs):
    install_dbox(tree)
    res = tmp_path / "apply.json"
    run = helper("apply", "--port", PORT, "--cert-dir", certs, "--result", res,
                 "--livemotion", tree)
    assert run.returncode == 0, run.stdout + run.stderr
    assert json.loads(res.read_text(encoding="utf8"))["ok"] is True
    assert status(PORT, certs / "livemotion.crt", tree).points_here is True
    assert (tree / "LiveMotionConnector" / "livemotion.crt.sc-api-backup").read_bytes() == DBOX_CERT

    res = tmp_path / "restore.json"
    run = helper("restore", "--cert-dir", certs, "--result", res, "--livemotion", tree)
    assert run.returncode == 0, run.stdout + run.stderr
    answer = json.loads(res.read_text(encoding="utf8"))
    assert answer["ok"] is True, answer
    assert_dbox_back(tree)
    # StarCitizen\ was made by the setup: D-BOX's library stays, SC Shaker's files go.
    assert files(tree / "StarCitizen") == ["dbxLive64.dll"]
    assert "StarCitizen/LiveMotionConnector.config: removed" in answer["message"]


def test_module_run_reports_failure_in_the_result(tmp_path, certs):
    res = tmp_path / "res.json"
    run = helper("apply", "--port", PORT, "--cert-dir", certs, "--result", res,
                 "--livemotion", tmp_path / "Empty")
    assert run.returncode == 1
    answer = json.loads(res.read_text(encoding="utf8"))
    assert answer["ok"] is False and "not installed" in answer["message"]


# -- restore where D-BOX kept no originals ---------------------------------------

def test_restore_when_star_citizen_has_no_backups(tree, certs):
    """HaptiSync re-created StarCitizen\\ without a config, then the user set up
    again: only LiveMotionConnector\\ has originals kept."""
    install_dbox(tree)
    dbox_star_citizen(tree)
    assert run_apply(certs, PORT, livemotion=tree)[0]
    assert not list((tree / "StarCitizen").glob("*.sc-api-backup"))
    ok, msg = run_restore(certs, livemotion=tree)
    assert ok, msg
    assert_dbox_back(tree)
    assert files(tree / "StarCitizen") == ["dbxInfo.xml", "dbxLive64.dll"]


def test_restore_when_no_folder_has_backups(tree, certs):
    install_dbox(tree)
    assert run_apply(certs, PORT, livemotion=tree)[0]
    for bak in tree.rglob("*.sc-api-backup"):
        bak.unlink()                        # D-BOX's originals are gone
    ok, msg = run_restore(certs, livemotion=tree)
    assert ok, msg
    assert files(tree / "LiveMotionConnector") == ["dbxLive64.dll"]
    assert files(tree / "StarCitizen") == ["dbxLive64.dll"]


def test_restore_keeps_an_original_it_put_back(tree, certs):
    """D-BOX had a config but no certificate: the config comes back, SC
    Shaker's certificate goes, nothing else is touched."""
    install_dbox(tree)
    (tree / "LiveMotionConnector" / "livemotion.crt").unlink()
    (tree / "UniversalHaptiCode").mkdir()
    (tree / "UniversalHaptiCode" / "livemotion.crt").write_bytes(b"someone else's")
    assert run_apply(certs, PORT, livemotion=tree)[0]
    ok, msg = run_restore(certs, livemotion=tree)
    assert ok, msg
    c = tree / "LiveMotionConnector"
    assert files(c) == ["LiveMotionConnector.config", "dbxLive64.dll"]
    assert c.joinpath("LiveMotionConnector.config").read_text(encoding="utf8") == DBOX_CONFIG
    assert files(tree / "UniversalHaptiCode") == ["livemotion.crt"]


def test_restore_without_the_certificate_only_puts_back(tree, certs):
    install_dbox(tree)
    assert run_apply(certs, PORT, livemotion=tree)[0]
    ok, msg = run_restore(None, livemotion=tree)
    assert ok, msg
    assert_dbox_back(tree)
    assert "LiveMotionConnector.config" in files(tree / "StarCitizen")


def _wait_done(job, secs=5):
    end = time.time() + secs
    while job.state()["running"] and time.time() < end:
        time.sleep(0.01)
    return job.state()


def test_setup_job_reports_cancel(tmp_path, certs, monkeypatch):
    def cancelled(exe, params, directory):
        raise OSError(None, "cancelled", None, connector.ERROR_CANCELLED)
    monkeypatch.setattr(connector, "_shell_execute_runas", cancelled)
    job = SetupJob()
    job.start(PORT, certs, tmp_path / "result.json")
    st = _wait_done(job)
    assert st["running"] is False and st["ok"] is False
    assert "Windows did not allow it" in st["message"]


def test_setup_job_helper_crash(tmp_path, certs, monkeypatch):
    result = tmp_path / "result.json"
    result.write_text('{"ok": true, "message": "stale"}')      # must be removed first
    seen = {}

    def launch(exe, params, directory):
        seen.update(exe=exe, params=params, directory=directory,
                    stale_gone=not result.exists())
        return 0
    monkeypatch.setattr(connector, "_shell_execute_runas", launch)
    monkeypatch.setattr(connector, "_wait_process", lambda h, t: True)
    job = SetupJob()
    job.start(PORT, certs, result)
    st = _wait_done(job)
    assert st["running"] is False and st["ok"] is False
    assert "without a result" in st["message"]
    assert seen["stale_gone"] and f'--result "{result}"' in seen["params"]
    assert seen["params"].startswith("-E -s -m shaker.connector apply")
    assert seen["directory"] == str(connector.CODE_ROOT)


def run_for_real(tree, seen):
    """In place of the elevated start: run the very command line it was given,
    without elevation, from the folder it names, against the fake tree."""
    def launch(exe, params, directory):
        seen.update(exe=exe, params=params)
        done = subprocess.run(f'"{exe}" {params} --livemotion "{tree}"', cwd=directory,
                              capture_output=True, timeout=60)
        seen["returncode"] = done.returncode
        return 0                            # no handle: it has already ended
    return launch


def test_setup_job_command_line_patches_for_real(tmp_path, tree, certs, monkeypatch, caplog):
    install_dbox(tree)
    result = tmp_path / "data" / "connector-result.json"
    seen = {}
    monkeypatch.setattr(connector, "_shell_execute_runas", run_for_real(tree, seen))
    job = SetupJob()
    with caplog.at_level("INFO", logger="shaker.connector"):
        job.start(PORT, certs, result)
        st = _wait_done(job, 60)
    assert st == {"running": False, "ok": True,
                  "message": "Connector set up. Start (or restart) Star Citizen."}, seen
    assert seen["exe"].lower().endswith("pythonw.exe") and seen["returncode"] == 0
    assert status(PORT, certs / "livemotion.crt", tree).points_here is True
    # Upstream's own report goes to the log, not the page.
    assert "installed our certificate" in caplog.text


def test_waiting_message_points_at_the_taskbar(tmp_path, certs, monkeypatch):
    started = []
    monkeypatch.setattr(connector, "_shell_execute_runas",
                        lambda exe, params, directory: started.append(1) or 0)
    monkeypatch.setattr(connector, "_wait_process", lambda h, t: time.sleep(0.3) or True)
    job = SetupJob()
    job.start(PORT, certs, tmp_path / "result.json")
    st = job.state()
    assert st["running"] is True and "flashing shield on the taskbar" in st["message"]
    _wait_done(job)


class _FakeShell32:
    """ShellExecuteExW failing with `error`, as Windows reports it."""

    def __init__(self, error):
        self.error = error

    def ShellExecuteExW(self, info):
        import ctypes
        ctypes.set_last_error(self.error)
        return 0


def test_a_declined_prompt_is_read_from_the_last_error(tmp_path, certs, monkeypatch):
    monkeypatch.setattr(connector, "_shell32", lambda: _FakeShell32(connector.ERROR_CANCELLED))
    with pytest.raises(OSError) as err:
        connector._shell_execute_runas("python.exe", "", str(tmp_path))
    assert err.value.winerror == connector.ERROR_CANCELLED
    job = SetupJob()
    job.start(PORT, certs, tmp_path / "result.json")
    assert _wait_done(job)["message"] == connector.CANCEL_MESSAGE

    monkeypatch.setattr(connector, "_shell32", lambda: _FakeShell32(2))    # file not found
    job.start(PORT, certs, tmp_path / "result.json")
    assert _wait_done(job)["message"].startswith("Could not start the setup")


def test_no_port_never_points_here(tree, certs):
    install_dbox(tree)
    assert run_apply(certs, PORT, livemotion=tree)[0]
    assert status(None, certs / "livemotion.crt", tree).points_here is False


def test_setup_job_success_and_timeout(tmp_path, certs, monkeypatch):
    result = tmp_path / "result.json"

    def launch(exe, params, directory):
        result.write_text('{"ok": true, "message": "done"}')
        return 0
    monkeypatch.setattr(connector, "_shell_execute_runas", launch)
    monkeypatch.setattr(connector, "_wait_process", lambda h, t: True)
    job = SetupJob()
    job.start(PORT, certs, result)
    assert _wait_done(job) == {"running": False, "ok": True, "message": "done"}

    monkeypatch.setattr(connector, "_wait_process", lambda h, t: False)
    job.start(PORT, certs, result)
    st = _wait_done(job)
    assert st["running"] is False and st["ok"] is False and "too long" in st["message"]
