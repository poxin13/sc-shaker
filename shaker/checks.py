"""The setup checklist shown at the top of the control page.

`evaluate` is pure: `App.checks()` gathers the facts into `CheckInputs`, this
turns them into plain-language items. Each item is
`{"id", "state": ok|warn|fail, "title", "detail", "fix"}`, where `fix` names a
button the page knows how to show (`open_dbox`, `setup_connector`,
`choose_device`) or is None.
"""
from __future__ import annotations

from dataclasses import dataclass

from .connector import ConnectorStatus
from .gamecheck import Channel

# The game opens its stream and logs its D-BOX setup within a moment of each
# other; a connection this close before the logged setup still counts.
CONNECT_SLACK_S = 10.0


@dataclass
class CheckInputs:
    connector: ConnectorStatus
    port: int | None
    port_error: str | None
    audio: dict
    connected: bool
    game_running: bool
    app_started: float              # epoch seconds, as are the next two
    last_dbox: float | None         # the game's last D-BOX setup, from Game.log
    last_connect: float | None      # when the game last opened its stream here
    channel: Channel | None


def _item(id: str, state: str, title: str, detail: str, fix: str | None = None) -> dict:
    return {"id": id, "state": state, "title": title, "detail": detail, "fix": fix}


def _dbox(i: CheckInputs) -> dict:
    if i.connector.installed:
        return _item("dbox", "ok", "D-BOX HaptiSync Center is installed",
                     "Star Citizen uses it to send motion data.")
    return _item("dbox", "fail", "D-BOX HaptiSync Center is not installed",
                 "Star Citizen sends its motion data through this free program from "
                 "D-BOX. Install it, then come back to this page.", "open_dbox")


def _connector(i: CheckInputs) -> dict:
    if not i.connector.installed:
        return _item("connector", "fail", "Star Citizen is not pointed at this app yet",
                     "Install D-BOX HaptiSync Center first, then this can be set up.")
    if i.port is None:
        return _item("connector", "warn", "The connector cannot be checked yet",
                     "This app is not listening for the game (see below), so there "
                     "is nothing to point the game at yet.")
    if i.connector.points_here:
        return _item("connector", "ok", "Star Citizen is pointed at this app",
                     "The game will send its motion data here.")
    folders = i.connector.folders
    if folders and all(f.aimed(i.port) for f in folders) and not all(f.dll for f in folders):
        return _item("connector", "fail", "The game's copy of D-BOX's connector is missing",
                     "Star Citizen loads D-BOX's connector from its own folder, and the "
                     "file is not there (a D-BOX update can remove it). One button puts "
                     "it back. Windows will ask you to allow it.", "setup_connector")
    return _item("connector", "fail", "Star Citizen is not pointed at this app yet",
                 "One button changes D-BOX's settings so the game talks to this app. "
                 "Windows will ask you to allow it.", "setup_connector")


def _dll(i: CheckInputs) -> dict:
    """Only ever a warning: the page still says "Setup looks good." with it."""
    if i.connector.dll_genuine is False:
        return _item("dll", "warn", "D-BOX's connector is a different version",
                     "A different version of D-BOX's connector than the one SC Shaker "
                     "was tested with (HaptiSync Center 1.4.0). It may still work.")
    return _item("dll", "ok", "D-BOX's connector is the tested version",
                 "The one from HaptiSync Center 1.4.0.")


def _port(i: CheckInputs) -> dict:
    if i.port_error:
        return _item("port", "fail", "This app cannot listen for the game",
                     i.port_error)
    if i.port is None:
        return _item("port", "fail", "This app cannot listen for the game",
                     "It is not listening yet. Restart the app.")
    return _item("port", "ok", "This app is listening for the game",
                 f"Waiting on port {i.port}.")


def _sound(i: CheckInputs) -> dict:
    error, device = i.audio.get("error"), i.audio.get("device")
    if error:
        return _item("sound", "fail", "The sound card has a problem", str(error),
                     "choose_device")
    if not device:
        return _item("sound", "fail", "No sound card is chosen",
                     "Pick the sound card your shaker amplifier is plugged into.",
                     "choose_device")
    return _item("sound", "ok", "Sound goes to your shaker", f"Playing through {device}.")


def _game(i: CheckInputs) -> dict:
    if i.connected:
        detail = "Connected."
        if i.channel is not None:
            detail = f"Connected: {i.channel.name}, {i.channel.branch or 'unknown version'}."
        return _item("game", "ok", "Star Citizen is connected", detail)
    title = "Star Citizen is not connected"
    if not i.game_running:
        return _item("game", "warn", title, "Start the game when you are ready.")
    if i.last_dbox is None or i.last_dbox <= i.app_started:
        return _item("game", "warn", title,
                     "The game is running but has not set up D-BOX since this app "
                     "started. It connects the next time the game sets up D-BOX; "
                     "restarting the game is the sure way.")
    if i.last_connect is None or i.last_connect < i.last_dbox - CONNECT_SLACK_S:
        return _item("game", "fail", title,
                     "The game tried to connect but could not reach this app. Check "
                     "that the connector item above is ticked, then restart the game.")
    return _item("game", "warn", title,
                 "The game connected earlier but has gone quiet. Restart the game "
                 "if the shakers stay silent.")


def evaluate(i: CheckInputs) -> list[dict]:
    return [_dbox(i), _connector(i), _dll(i), _port(i), _sound(i), _game(i)]
