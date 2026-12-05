"""The A/B feel switches in the telemetry: a burst of hits builds one rumble."""
from __future__ import annotations

import copy

import pytest

from rig import hit, ship_frame, replay
from shaker.settings import DEFAULTS


def _on(rig, *keys):
    rig.sink.s["feel_b"] = {k: True for k in keys}


def replay_with(name, monkeypatch, feel_b):
    settings = copy.deepcopy(DEFAULTS)
    settings["feel_b"] = feel_b
    return replay(name, monkeypatch, settings)


def test_one_hit_thuds_and_rumbles_briefly(rig):
    _on(rig, "hit_rumble"); rig.send(hit(15.0))
    assert len(rig.engine.fired("hit_taken")) == 1
    assert rig.engine.level_at("rumble", rig.t) == pytest.approx(0.25 / 1.5, abs=0.02)
    for _ in range(30):
        rig.send(ship_frame(speed=50.0))
    assert rig.engine.level_at("rumble", rig.t) == 0.0


def test_a_burst_builds_one_rumble(rig):
    _on(rig, "hit_rumble")
    for _ in range(20):
        rig.send(hit(15.0), dt=0.05)
    assert len(rig.engine.fired("hit_taken")) == 1
    lv = [l for _, l in rig.engine.levels["rumble"]]
    assert max(lv) <= 1.0 and max(lv) > 0.6


def test_b_hits_clip_rumbles(monkeypatch):
    rig = replay_with("b_hits", monkeypatch, feel_b={"hit_rumble": True})
    assert len(rig.engine.fired("hit_taken")) < 11
    assert max(l for _, l in rig.engine.levels["rumble"]) >= 0.3
