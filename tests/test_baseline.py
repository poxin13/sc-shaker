"""Freeze what the telemetry sink plays for every recorded clip.

The baseline is written from the code as it stands (set SC_SHAKER_WRITE_BASELINE=1)
and compared exactly afterwards. A task that changes an effect on purpose removes
that effect from BASELINE_EFFECTS, with a comment saying why.
"""
from __future__ import annotations

import json
import os

import pytest

from rig import CLIPS_DIR, CLIP_NAMES, replay

BASELINE_PATH = CLIPS_DIR / "baseline.json"

# The effects the clips pin, as a literal so later additions to settings.EFFECTS do not grow it.
# 0.3.0: no quantum at a spawn (all-zero freeze)
# 0.3.0: event 8 plays as Explosions (no clip holds a collision)
# 0.3.0: one tap per step, sized by the game
# 0.4.1: ship gun kicks sized by the gun (the g_burst entry was written again)
BASELINE_EFFECTS = {
    "shipgun", "missile", "thrust", "speed", "maneuver",
    "wormhole", "power", "gear", "ship", "weapon", "heartbeat",
}


def summarize(engine) -> dict:
    triggers = [[round(t, 3), effect, round(strength, 4), variant]
                for t, effect, strength, variant in engine.triggers]
    levels: dict[str, list[list[float]]] = {}
    for effect, calls in engine.levels.items():
        kept: list[list[float]] = []
        for t, level in calls:
            level = round(level, 4)
            if not kept or kept[-1][1] != level:
                kept.append([round(t, 3), level])
        levels[effect] = kept
    return {"triggers": triggers, "levels": levels}


def only(summary: dict, effects) -> dict:
    return {
        "triggers": [tr for tr in summary["triggers"] if tr[1] in effects],
        "levels": {e: v for e, v in summary["levels"].items() if e in effects},
    }


def load_baseline() -> dict:
    return json.loads(BASELINE_PATH.read_text(encoding="utf8"))


def write_entry(name: str, summary: dict) -> None:
    data = load_baseline() if BASELINE_PATH.exists() else {}
    data[name] = summary
    BASELINE_PATH.write_text(json.dumps(data, sort_keys=True, indent=1) + "\n", encoding="utf8")


@pytest.mark.parametrize("name", CLIP_NAMES)
def test_clip_matches_baseline(name, monkeypatch):
    got = summarize(replay(name, monkeypatch).engine)
    if os.environ.get("SC_SHAKER_WRITE_BASELINE"):
        write_entry(name, got)
        pytest.skip("baseline written")
    want = load_baseline()[name]
    assert only(got, BASELINE_EFFECTS) == only(want, BASELINE_EFFECTS)
