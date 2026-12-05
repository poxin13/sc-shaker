"""The copyable report: scrubbing and layout. Facts are built by hand."""
from __future__ import annotations

from shaker import report


def test_scrub_paths():
    out = report.scrub(r"C:\Users\José Smith\AppData\x and C:/Users/josé smith/x",
                       user="José Smith", computer="")
    assert out == r"%USERPROFILE%\AppData\x and %USERPROFILE%/x"


def test_scrub_short_name():
    out = report.scrub(r"C:\Users\bob\a and bobsled and bob", user="bob", computer="")
    assert out == r"%USERPROFILE%\a and bobsled and <user>"
    assert report.scrub(r"C:\Users\pc\a and pc", user="pc", computer="") == \
        r"%USERPROFILE%\a and pc"


def test_scrub_computer():
    out = report.scrub("host DESKTOP-ABC123 and desktop-abc123x", user="",
                       computer="DESKTOP-ABC123")
    assert out == "host <computer> and <computer>x"


def _facts(user="alice"):
    return {
        "user": user, "computer": "RIG-01",
        "version": "0.2.0", "install_kind": "installer",
        "platform": "Windows-11", "python": "3.13.1",
        "checks": [{"id": "audio", "state": "ok", "title": "Sound card",
                    "detail": "Fine", "fix": None},
                   {"id": "connector", "state": "fail", "title": "Connector",
                    "detail": f"C:\\Users\\{user}\\x missing", "fix": "setup_connector"}],
        "connector": {"installed": True, "dll_genuine": True, "points_here": False,
                      "folders": [{"name": "StarCitizen", "exists": True, "host": "127.0.0.1",
                                   "port": 51666, "cn": "LiveMotionComm",
                                   "cert_matches": True}]},
        "connections": [
            {"opened": "22:08:02", "app_key": "StarCitizen", "app_version": "1",
             "closed": "23:08:31", "posted": 855719},
            {"opened": "23:30:00", "app_key": "StarCitizen", "app_version": "1",
             "closed": None, "posted": None}],
        "seen": [{"key": 12, "name": "Impact", "posted": 40}],
        "sound": {"device": "Speakers", "playing": True, "error": None, "sample_rate": 48000},
        "settings": {"band_low": 22.0, "band_high": 70.0, "centre": 31.0,
                     "master": 0.7, "muted": False, "device": "Speakers"},
        "game_running": True,
        "channels": [
            {"name": "LIVE", "branch": "sc-alpha-4.10.0", "build": "13220821",
             "dbox": ["12:00:00 DBOX hello"]},
            {"name": "PTU", "branch": "sc-alpha-4.11.0", "build": "1", "dbox": []},
            {"name": "EPTU", "branch": None, "build": None, "dbox": []}],
        "log": [f"line {i}" for i in range(80)]
               + ["REGISTER_EVENT {" + "x" * 500 + "}", f"opened C:\\Users\\{user}\\log"],
    }


def test_build_report_sections():
    text = report.build_report(_facts())
    for heading in ("Version and install", "Setup checks", "Connector", "Game connections",
                    "Events seen", "Sound", "Settings", "Game channels", "Recent log"):
        assert f"## {heading}" in text
    assert "LIVE sc-alpha-4.10.0 (13220821)" in text
    # 82 log lines in, the last 60 kept: "line 22" is the first
    assert "line 22" in text and "line 21" not in text and "line 79" in text
    register = [ln for ln in text.splitlines() if "REGISTER_EVENT" in ln]
    assert register and all(len(ln) <= 120 for ln in register)
    assert "StarCitizen" in text and "855719" in text


def test_report_never_contains_user():
    text = report.build_report(_facts("alice"))
    assert "alice" not in text.lower()
    assert "RIG-01" not in text
    assert "%USERPROFILE%" in text


def test_parse_connections_hides_api_key():
    lines = [
        "22:08:02 INFO  stream OPEN from ipv4:127.0.0.1:62007",
        "22:08:02 INFO  INITIALIZE appKey='StarCitizen' appVersion=1 apiKey='LiveMotionApiMD.13289'",
        "23:08:31 INFO  TERMINATE",
        "23:08:31 INFO  stream CLOSED from ipv4:127.0.0.1:62007 (events posted: 855719)",
        "23:30:00 INFO  stream OPEN from ipv4:127.0.0.1:62100",
    ]
    conns = report.parse_connections(lines)
    assert conns[0] == {"opened": "22:08:02", "app_key": "StarCitizen", "app_version": "1",
                        "closed": "23:08:31", "posted": 855719}
    assert conns[1]["closed"] is None
    # nor does the raw log excerpt carry it
    text = report.build_report({**_facts(), "connections": conns, "log": lines})
    assert "LiveMotionApiMD" not in text and "appKey='StarCitizen'" in text
