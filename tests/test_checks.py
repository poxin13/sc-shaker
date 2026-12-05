"""The setup checklist: what is wrong, in plain words, and which fix helps."""
from __future__ import annotations

from pathlib import Path

from shaker.checks import CheckInputs, evaluate
from shaker.connector import ConnectorStatus
from shaker.gamecheck import Channel

CHANNEL = Channel("LIVE", Path("C:/Games/LIVE"), "sc-alpha-4.10.0", "123")
AUDIO_OK = {"device": "Fosi Audio", "playing": True, "error": None,
            "sample_rate": 48000, "channels": 2}


def inputs(**over) -> CheckInputs:
    base = dict(
        connector=ConnectorStatus(installed=True, dll_genuine=True, folders=[],
                                  points_here=True),
        port=51666, port_error=None, audio=dict(AUDIO_OK), connected=True,
        game_running=True, app_started=1000.0, last_dbox=2000.0, last_event=2001.0,
        channel=CHANNEL)
    base.update(over)
    return CheckInputs(**base)


def by_id(i: CheckInputs) -> dict:
    return {c["id"]: c for c in evaluate(i)}


def test_all_good_and_connected():
    checks = evaluate(inputs())
    assert [c["id"] for c in checks] == ["dbox", "connector", "dll", "port", "sound", "game"]
    assert all(c["state"] == "ok" for c in checks)
    game = checks[-1]
    assert "LIVE" in game["detail"] and "sc-alpha-4.10.0" in game["detail"]


def test_not_installed():
    c = by_id(inputs(connector=ConnectorStatus(False, None, [], False)))
    assert c["dbox"]["state"] == "fail" and c["dbox"]["fix"] == "open_dbox"
    assert c["connector"]["fix"] is None
    assert "install" in c["connector"]["detail"].lower()
    assert c["connector"]["state"] != "ok"


def test_not_pointing_here():
    c = by_id(inputs(connector=ConnectorStatus(True, True, [], False)))
    assert c["connector"]["state"] == "fail"
    assert c["connector"]["fix"] == "setup_connector"


def test_modified_dll_is_only_a_warning():
    c = by_id(inputs(connector=ConnectorStatus(True, False, [], True)))
    assert c["dll"]["state"] == "warn"
    assert all(x["state"] != "fail" for x in c.values())


def test_port_error():
    c = by_id(inputs(port=None, port_error="Port 51666 is not available"))
    assert c["port"]["state"] == "fail"
    assert "Port 51666 is not available" in c["port"]["detail"]


def test_no_sound_device():
    c = by_id(inputs(audio={**AUDIO_OK, "device": None}))
    assert c["sound"]["state"] == "fail" and c["sound"]["fix"] == "choose_device"


def test_sound_error():
    c = by_id(inputs(audio={**AUDIO_OK, "error": "device busy"}))
    assert c["sound"]["state"] == "fail"
    assert "device busy" in c["sound"]["detail"]


def test_game_not_running():
    g = by_id(inputs(connected=False, game_running=False))["game"]
    assert g["state"] == "warn"
    assert "start" in g["detail"].lower()


def test_game_running_without_dbox_setup_since_start():
    g = by_id(inputs(connected=False, last_dbox=500.0, last_event=None))["game"]
    assert g["state"] == "warn"
    assert "next time" in g["detail"]
    assert "restart" in g["detail"].lower()


def test_game_tried_but_could_not_reach_app():
    g = by_id(inputs(connected=False, last_dbox=2000.0, last_event=None))["game"]
    assert g["state"] == "fail"
    assert "could not reach" in g["detail"]
    g = by_id(inputs(connected=False, last_dbox=2000.0, last_event=1500.0))["game"]
    assert g["state"] == "fail"
