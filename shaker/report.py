"""A Markdown report to paste into a GitHub issue.

`collect_facts` reads the running app and its files into a plain dict;
`build_report` turns a facts dict into text and is pure. The finished text goes
through `scrub`, so the Windows user name and computer name never leave the
machine. Nothing is sent anywhere: the user copies the text and pastes it.
"""
from __future__ import annotations

import os
import platform
import re
from pathlib import Path
from typing import Any

from . import __version__
from . import connector as connector_mod
from . import gamecheck as gamecheck_mod
from .home import install_kind

LOG_LINES = 60          # recent log lines in the report
LINE_MAX = 120          # longest log line; REGISTER_EVENT lines are huge
DBOX_LINES = 5          # Game.log DBOX lines per channel
MIN_NAME = 3            # shorter names are only scrubbed inside paths
SETTINGS = ("band_low", "band_high", "centre", "hum_low", "master", "muted", "device")

_OPEN = re.compile(r"^(\S+)\s+\w+\s+stream OPEN")
_CLOSED = re.compile(r"^(\S+)\s+\w+\s+stream CLOSED.*events posted: (\d+)")
_API_KEY = re.compile(r"apiKey='?[^'\s]*'?")          # a cut line may lack the quotes
_INIT = re.compile(r"INITIALIZE appKey='([^']*)' appVersion=(\S+)")


def scrub(text: str, user: str | None = None, computer: str | None = None,
          profile: str | None = None) -> str:
    """Hide the Windows user, profile folder and computer name (case-insensitive).

    The profile folder (which can differ from the user name, e.g.
    C:\\Users\\johns) and the user name inside a C:\\Users path become
    %USERPROFILE%; elsewhere a whole-word match of either name becomes <user>,
    but only for names of 3+ characters (a two-letter name would mangle
    ordinary words). The computer name becomes <computer> wherever it appears."""
    user = os.environ.get("USERNAME", "") if user is None else user
    computer = os.environ.get("COMPUTERNAME", "") if computer is None else computer
    if profile is None:
        profile = os.environ.get("USERPROFILE") or str(Path.home())
    names = [user]
    parts = [p for p in re.split(r"[\\/]+", profile) if p]
    if len(parts) >= 2:                                  # never just a drive
        text = re.sub(r"[\\/]+".join(re.escape(p) for p in parts) + r"(?!\w)",
                      lambda _m: "%USERPROFILE%", text, flags=re.IGNORECASE)
        names.append(parts[-1])
    for name in names:
        if not name:
            continue
        text = re.sub(r"[A-Za-z]:[\\/]+Users[\\/]+" + re.escape(name) + r"(?!\w)",
                      lambda _m: "%USERPROFILE%", text, flags=re.IGNORECASE)
        if len(name) >= MIN_NAME:
            text = re.sub(r"(?<!\w)" + re.escape(name) + r"(?!\w)", "<user>", text,
                          flags=re.IGNORECASE)
    if len(computer) >= MIN_NAME:
        text = re.sub(re.escape(computer), "<computer>", text, flags=re.IGNORECASE)
    return text


def parse_connections(lines: list[str], keep: int = 5) -> list[dict[str, Any]]:
    """The game's recent connections from the app log, oldest first.

    Only the appKey and appVersion are kept; the apiKey is left out."""
    conns: list[dict[str, Any]] = []
    for line in lines:
        if m := _OPEN.match(line):
            conns.append({"opened": m.group(1), "app_key": None, "app_version": None,
                          "closed": None, "posted": None})
        elif conns and (m := _INIT.search(line)):
            conns[-1]["app_key"], conns[-1]["app_version"] = m.group(1), m.group(2)
        elif conns and (m := _CLOSED.match(line)):
            conns[-1]["closed"], conns[-1]["posted"] = m.group(1), int(m.group(2))
    return conns[-keep:]


def _read_log(root) -> list[str]:
    lines: list[str] = []
    for name in ("shaker.log.1", "shaker.log"):          # older first
        try:
            lines += (root / name).read_text("utf8", errors="replace").splitlines()
        except OSError:
            pass
    return lines


def collect_facts(app) -> dict[str, Any]:
    """Everything the report says, read from the app now."""
    state = app.state()
    watch = app.game_watch.snapshot()
    conn = connector_mod.status(app.game_port, app.root / "certs" / "livemotion.crt",
                                app._livemotion)
    log = _read_log(app.root)
    return {
        "version": __version__,
        "install_kind": install_kind(),
        "platform": platform.platform(),
        "python": platform.python_version(),
        "checks": app.checks()["checks"],
        "connector": {"installed": conn.installed, "dll_genuine": conn.dll_genuine,
                      "points_here": conn.points_here if app.game_port else None,
                      "folders": [vars(f) for f in conn.folders]},
        "connections": parse_connections(log),
        "seen": state["seen"],
        "sound": {k: state["audio"].get(k)
                  for k in ("device", "playing", "error", "sample_rate")},
        "settings": {k: state["settings"].get(k) for k in SETTINGS},
        "game_running": watch["running"],
        "channels": [{"name": c.name, "branch": c.branch, "build": c.build,
                      "dbox": gamecheck_mod.dbox_lines(c.folder / "Game.log", DBOX_LINES)}
                     for c in watch["channels"]],
        "log": log[-LOG_LINES:],
    }


def _yes(value: Any) -> str:
    return "unknown" if value is None else ("yes" if value else "no")


def build_report(facts: dict[str, Any]) -> str:
    """Markdown from a facts dict, scrubbed of the user and computer name."""
    f = facts

    def clean(text: str, limit: int | None = None) -> str:
        # Redact and scrub first, then cut: a cut must never split a name.
        text = scrub(_API_KEY.sub("apiKey='…'", text), f.get("user"), f.get("computer"),
                     f.get("profile"))
        return text if limit is None or len(text) <= limit else text[:limit - 1] + "…"

    out: list[str] = ["# SC Shaker report", ""]

    out += ["## Version and install", "",
            f"- SC Shaker {f['version']} ({f['install_kind']} install)",
            f"- {f['platform']}, Python {f['python']}", ""]

    out += ["## Setup checks", ""]
    for c in f["checks"]:
        out.append(f"- **{c['state'].upper()}** {c['title']}: {c['detail']}")
    out.append("")

    c = f["connector"]
    out += ["## Connector", "",
            f"- Installed: {_yes(c['installed'])}; original DLL: {_yes(c['dll_genuine'])}; "
            f"points at this app: {_yes(c['points_here'])}"]
    for d in c["folders"]:
        out.append(f"- {d['name']}: {'present' if d['exists'] else 'missing'}, "
                   f"{d['host']}:{d['port']}, CN {d['cn']}, "
                   f"certificate {'matches' if d['cert_matches'] else 'differs'}")
    out.append("")

    out += ["## Game connections", ""]
    if not f["connections"]:
        out.append("- None in the log")
    for k in f["connections"]:
        name = f"{k['app_key'] or '?'} v{k['app_version'] or '?'}"
        end = (f"closed {k['closed']}, {k['posted']} events" if k["closed"]
               else "still open")
        out.append(f"- {k['opened']} {name}: {end}")
    out.append("")

    out += ["## Events seen", ""]
    if not f["seen"]:
        out.append("- None yet")
    for e in f["seen"]:
        out.append(f"- {e['name'] or e['key']} ({e['key']}): {e['posted']}")
    out.append("")

    s = f["sound"]
    out += ["## Sound", "",
            f"- Device: {s['device']}; playing: {_yes(s['playing'])}; "
            f"sample rate: {s['sample_rate']}"]
    if s["error"]:
        out.append(f"- Error: {s['error']}")
    out.append("")

    out += ["## Settings", ""]
    out += [f"- {k}: {v}" for k, v in f["settings"].items()]
    out.append("")

    out += ["## Game channels", "", f"- Star Citizen running: {_yes(f['game_running'])}"]
    if not f["channels"]:
        out.append("- No game folders found")
    for ch in f["channels"]:
        out.append(f"- {ch['name']} {ch['branch'] or '?'} ({ch['build'] or '?'})")
        out += [f"  - `{clean(line, LINE_MAX)}`" for line in ch["dbox"]]
    out.append("")

    out += ["## Recent log", "", "```"]
    out += [clean(line, LINE_MAX) for line in f["log"][-LOG_LINES:]]
    out += ["```", ""]

    return clean("\n".join(out))
