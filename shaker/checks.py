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


@dataclass
class CheckInputs:
    connector: ConnectorStatus
    port: int | None
    port_error: str | None
    audio: dict
    connected: bool
    game_running: bool
    app_started: float              # epoch seconds, as are the next two
    last_dbox: float | None
    last_event: float | None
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
    if i.connector.points_here:
        return _item("connector", "ok", "Star Citizen is pointed at this app",
                     "The game will send its motion data here.")
    return _item("connector", "fail", "Star Citizen is not pointed at this app yet",
                 "One button changes D-BOX's settings so the game talks to this app. "
                 "Windows will ask you to allow it.", "setup_connector")


def _dll(i: CheckInputs) -> dict:
    title = "D-BOX's program file is the original"
    if i.connector.dll_genuine is False:
        return _item("dll", "warn", "D-BOX's program file has been changed",
                     "It is not the file D-BOX ships. This may be fine if you changed "
                     "it on purpose; if the game never connects, reinstall D-BOX "
                     "HaptiSync Center.")
    return _item("dll", "ok", title, "Nothing unusual found.")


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
        where = ""
        if i.channel is not None:
            where = f" ({i.channel.name}, {i.channel.branch or 'unknown version'})"
        return _item("game", "ok", "Star Citizen is connected",
                     f"The game is sending motion data{where}.")
    title = "Star Citizen is not connected"
    if not i.game_running:
        return _item("game", "warn", title, "Start the game when you are ready.")
    if i.last_dbox is None or i.last_dbox <= i.app_started:
        return _item("game", "warn", title,
                     "The game is running but has not set up D-BOX since this app "
                     "started. It connects the next time the game sets up D-BOX; "
                     "restarting the game is the sure way.")
    if i.last_event is None or i.last_event < i.last_dbox:
        return _item("game", "fail", title,
                     "The game tried to connect but could not reach this app. Check "
                     "that the connector item above is ticked, then restart the game.")
    return _item("game", "warn", title,
                 "The game connected earlier but has gone quiet. Restart the game "
                 "if the shakers stay silent.")


def evaluate(i: CheckInputs) -> list[dict]:
    return [_dbox(i), _connector(i), _dll(i), _port(i), _sound(i), _game(i)]
