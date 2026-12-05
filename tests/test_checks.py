"""The setup checklist: what is wrong, in plain words, and which fix helps."""
from __future__ import annotations

import socket
import time
from pathlib import Path

from shaker.checks import CheckInputs, evaluate
from shaker.connector import ConnectorStatus, FolderStatus
from shaker.gamecheck import Channel

CHANNEL = Channel("LIVE", Path("C:/Games/LIVE"), "sc-alpha-4.10.0", "123")
AUDIO_OK = {"device": "Fosi Audio", "playing": True, "error": None,
            "sample_rate": 48000, "channels": 2}


def inputs(**over) -> CheckInputs:
    base = dict(
        connector=ConnectorStatus(installed=True, dll_genuine=True, folders=[],
                                  points_here=True),
        port=51666, port_error=None, audio=dict(AUDIO_OK), connected=True,
        game_running=True, app_started=1000.0, last_dbox=2000.0, last_connect=1999.5,
        channel=CHANNEL)
    base.update(over)
    return CheckInputs(**base)


def by_id(i: CheckInputs) -> dict:
    return {c["id"]: c for c in evaluate(i)}


def test_all_good_and_connected():
    checks = evaluate(inputs())
    assert [c["id"] for c in checks] == ["dbox", "connector", "dll", "port", "sound", "game"]
    assert all(c["state"] == "ok" for c in checks)
    assert checks[-1]["detail"] == "Connected: LIVE, sc-alpha-4.10.0."
    assert by_id(inputs(channel=None))["game"]["detail"] == "Connected."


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


def test_game_folder_missing_the_dll():
    """Config and certificate point here, but the game's own copy of the DLL is
    gone: say so, and offer the setup that puts it back."""
    aimed = dict(exists=True, host="127.0.0.1", port=51666, cn="LiveMotionComm",
                 cert_matches=True)
    folders = [FolderStatus("LiveMotionConnector", dll=True, **aimed),
               FolderStatus("StarCitizen", dll=False, **aimed)]
    c = by_id(inputs(connected=False,
                     connector=ConnectorStatus(True, True, folders, False)))
    assert c["connector"]["state"] == "fail"
    assert c["connector"]["fix"] == "setup_connector"
    assert c["connector"]["title"] == "The game's copy of D-BOX's connector is missing"
    assert c["connector"]["detail"] == (
        "Star Citizen loads D-BOX's connector from its own folder, and the file is "
        "not there (a D-BOX update can remove it). One button puts it back. Windows "
        "will ask you to allow it.")


def test_modified_dll_is_only_a_warning():
    c = by_id(inputs(connector=ConnectorStatus(True, False, [], True)))
    assert c["dll"]["state"] == "warn"
    assert c["dll"]["detail"] == (
        "A different version of D-BOX's connector than the one SC Shaker was tested "
        "with (HaptiSync Center 1.4.0). It may still work.")
    assert all(x["state"] != "fail" for x in c.values())


def test_port_error():
    c = by_id(inputs(port=None, port_error="Another program is using port 51666"))
    assert c["port"]["state"] == "fail"
    assert "Another program is using port 51666" in c["port"]["detail"]
    # No port: the connector is not compared with anything and not offered for setup.
    c = by_id(inputs(port=None, port_error="x",
                     connector=ConnectorStatus(True, True, [], False)))
    assert c["connector"]["state"] == "warn" and c["connector"]["fix"] is None
    assert "cannot be checked" in c["connector"]["title"]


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
    g = by_id(inputs(connected=False, last_dbox=500.0, last_connect=None))["game"]
    assert g["state"] == "warn"
    assert "next time" in g["detail"]
    assert "restart" in g["detail"].lower()


def test_game_tried_but_could_not_reach_app():
    g = by_id(inputs(connected=False, last_dbox=2000.0, last_connect=None))["game"]
    assert g["state"] == "fail"
    assert "could not reach" in g["detail"]
    g = by_id(inputs(connected=False, last_dbox=2000.0, last_connect=1500.0))["game"]
    assert g["state"] == "fail"


def make_app(tmp_path, monkeypatch):
    """An App on a fake connector tree with D-BOX installed (fake DLL)."""
    from shaker import app as app_mod
    tree = tmp_path / "LiveMotion"
    (tree / "LiveMotionConnector").mkdir(parents=True)
    (tree / "LiveMotionConnector" / "dbxLive64.dll").write_bytes(b"not the real dll")
    monkeypatch.setenv("SC_SHAKER_LIVEMOTION", str(tree))
    data = tmp_path / "data"
    data.mkdir()
    return app_mod.App(data)


def test_port_in_use_says_what_to_do(tmp_path, monkeypatch):
    app = make_app(tmp_path, monkeypatch)
    with socket.socket() as busy:              # another program on the game port
        busy.bind(("127.0.0.1", 0))
        busy.listen()
        port = busy.getsockname()[1]
        assert port not in (8765, 51666)
        assert app.start_game_server(port, plaintext=True) is False
    assert "second copy of SC Shaker" in app.game_error
    assert "--port" not in app.game_error
    c = {x["id"]: x for x in app.checks()["checks"]}
    assert c["port"]["state"] == "fail" and c["port"]["detail"] == app.game_error
    assert c["connector"]["fix"] is None       # nothing to point the game at
    assert app.connector_setup() is False


class _Context:
    def peer(self):
        return "ipv4:127.0.0.1:50000"


def test_checks_use_the_time_the_game_last_connected(tmp_path, monkeypatch):
    app = make_app(tmp_path, monkeypatch)
    snapshot = {"channels": [], "running": True, "last_dbox": None,
                "last_dbox_channel": None}
    monkeypatch.setattr(app.game_watch, "snapshot", lambda: dict(snapshot))
    snapshot["last_dbox"] = time.time() + 1      # a D-BOX setup the app never saw
    assert {c["id"]: c for c in app.checks()["checks"]}["game"]["state"] == "fail"

    before = time.time()
    list(app.service.LiveMotionStream(iter([]), _Context()))    # opened, then closed
    assert app.service.last_open >= before and app.service._clients == 0
    snapshot["last_dbox"] = app.service.last_open + 1          # logged just after
    game = {c["id"]: c for c in app.checks()["checks"]}["game"]
    assert game["state"] == "warn" and "connected earlier" in game["detail"]


def test_game_that_connected_then_left_is_not_unreachable():
    """It keys on the connection, not on events: a game that connected at its
    D-BOX setup and then went to the menu (no events) reached the app."""
    for opened in (1995.0, 2000.0, 2001.0):
        g = by_id(inputs(connected=False, last_dbox=2000.0, last_connect=opened))["game"]
        assert g["state"] == "warn" and "connected earlier" in g["detail"], opened
