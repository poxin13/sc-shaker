"""Connector checks and setup. Everything runs on a fake tree under tmp_path:
the real D-BOX folder is never touched and no UAC prompt is ever raised."""
from __future__ import annotations

import json
import time

import pytest

from shaker import connector
from shaker.cert import ensure_cert
from shaker.connector import SetupJob, main, run_apply, status

PORT = 51666
DBOX_CONFIG = ("<Configuration><ReceiverIpAddress>127.0.0.1</ReceiverIpAddress>"
               "<ReceiverPort>61666</ReceiverPort>"
               "<CertificateCommonName>LiveMotionComm</CertificateCommonName>"
               "</Configuration>")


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
    (c / "livemotion.crt").write_bytes(b"dbox own certificate")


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
    assert seen["params"].startswith("-m shaker.connector apply")
    assert seen["directory"] == str(connector.CODE_ROOT)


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
