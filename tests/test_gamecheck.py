"""Finding the game, its branch and its D-BOX lines."""
from __future__ import annotations

import sys
from datetime import datetime, timezone
from pathlib import Path

from shaker import gamecheck

DATA = Path(__file__).parent / "data"
DBOX = ("<2026-12-04T03:08:02.989Z> [Notice] <DBOX Initialized> DBOX successfully "
        "initialized [Team_GameServices][Haptic]")
DBOX_TIME = datetime(2026, 12, 4, 3, 8, 2, 989000, tzinfo=timezone.utc).timestamp()


def _escaped(path: Path) -> str:
    return str(path).replace("\\", "\\\\") + "\\\\"


def test_launcher_roots_parses_escaped_paths(tmp_path):
    lib = tmp_path / "Games" / "StarCitizen"
    lib.mkdir(parents=True)
    logs = tmp_path / "logs"
    logs.mkdir()
    text = (DATA / "launcher.log").read_text(encoding="utf-8")
    text = text.replace("@@LIBRARY@@", _escaped(lib))
    text = text.replace("@@LIBRARY_UPPER@@", _escaped(lib).upper())
    (logs / "launcher.log").write_text(text, encoding="utf-8")
    assert gamecheck.launcher_roots(logs) == [lib]


def test_launcher_roots_without_logs(tmp_path):
    assert gamecheck.launcher_roots(tmp_path / "missing") == []


def test_find_channels(tmp_path):
    live = tmp_path / "LIVE"
    live.mkdir()
    (live / "build_manifest.id").write_text(
        '{"Data": {"Branch": "sc-alpha-4.10.0", "RequestedP4ChangeNum": "13220821"}}',
        encoding="utf-8")
    ptu = tmp_path / "PTU"
    ptu.mkdir()
    (ptu / "Game.log").write_text("hello\n", encoding="utf-8")
    (tmp_path / "EPTU").mkdir()  # neither file: not a channel
    channels = gamecheck.find_channels([tmp_path])
    assert [c.name for c in channels] == ["LIVE", "PTU"]
    assert (channels[0].folder, channels[0].branch, channels[0].build) == (
        live, "sc-alpha-4.10.0", "13220821")
    assert (channels[1].branch, channels[1].build) == (None, None)


def test_find_channels_garbled_manifest(tmp_path):
    (tmp_path / "LIVE").mkdir()
    (tmp_path / "LIVE" / "build_manifest.id").write_text("{not json", encoding="utf-8")
    (channel,) = gamecheck.find_channels([tmp_path])
    assert (channel.branch, channel.build) == (None, None)


def test_dbox_lines_and_time(tmp_path):
    log = tmp_path / "Game.log"
    newer = DBOX.replace("03:08:02", "03:09:30")
    log.write_text(f"noise\n{DBOX}\nmore noise\n{newer}\ntail\n", encoding="utf-8")
    assert gamecheck.dbox_lines(log) == [DBOX, newer]
    assert gamecheck.dbox_lines(log, last=1) == [newer]
    expected = datetime(2026, 12, 4, 3, 9, 30, 989000, tzinfo=timezone.utc).timestamp()
    assert gamecheck.last_dbox_setup(log) == expected


def test_last_dbox_setup_exact_value(tmp_path):
    log = tmp_path / "Game.log"
    log.write_text(DBOX + "\n", encoding="utf-8")
    assert gamecheck.last_dbox_setup(log) == DBOX_TIME


def test_missing_and_garbled(tmp_path):
    assert gamecheck.dbox_lines(tmp_path / "nope.log") == []
    assert gamecheck.last_dbox_setup(tmp_path / "nope.log") is None
    log = tmp_path / "Game.log"
    log.write_bytes(b"\xff\xfe DBOX without a time <DBOX Initialized>\n")
    assert len(gamecheck.dbox_lines(log)) == 1
    assert gamecheck.last_dbox_setup(log) is None


def test_game_running():
    assert gamecheck.game_running(Path(sys.executable).name) is True
    assert gamecheck.game_running(Path(sys.executable).name.upper()) is True
    assert gamecheck.game_running("no-such-process-1234.exe") is False


def test_gamewatch_snapshot_and_caching(tmp_path, monkeypatch):
    live = tmp_path / "LIVE"
    live.mkdir()
    (live / "Game.log").write_text(DBOX + "\n", encoding="utf-8")
    now = [100.0]
    scans, runs = [], []
    real_find = gamecheck.find_channels
    monkeypatch.setattr(gamecheck, "find_channels",
                        lambda roots=None: scans.append(1) or real_find(roots))
    watch = gamecheck.GameWatch(roots=[tmp_path], clock=lambda: now[0],
                                running=lambda: runs.append(1) or True)
    snap = watch.snapshot()
    assert set(snap) == {"channels", "running", "last_dbox", "last_dbox_channel"}
    assert snap["running"] is True
    assert snap["last_dbox_channel"] == "LIVE"
    assert snap["last_dbox"] == DBOX_TIME
    now[0] += 2.9
    watch.snapshot()
    assert (len(scans), len(runs)) == (1, 1)
    now[0] += 0.2  # 3.1 s: process list refreshed, files not
    watch.snapshot()
    assert (len(scans), len(runs)) == (1, 2)
    now[0] += 27.0  # 30.2 s since the first scan
    watch.snapshot()
    assert len(scans) == 2
