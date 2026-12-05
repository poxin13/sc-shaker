"""The A/B feel switches in the telemetry: a burst of hits builds one rumble."""
from __future__ import annotations

import copy
import time

import numpy as np
import pytest

from rig import hit, impact, load_clip, ship_frame, replay
from scapi.mapping import map_event
from shaker import engine
from shaker.settings import DEFAULTS
from shaker.telemetry import TelemetrySink

# The old A/B switch names; Task 2 rewrites these tests without them.
FEEL = ("hit_rumble", "size_pitch", "g_drop", "steady_maneuver", "rough_thrust",
        "cut_through", "calm_fire", "fewer_at_once", "steady_ducking")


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


def _shot_with_frame(rig, dt):
    # a ship-shot event carries no ship frame in a real clip: send both, split
    rig.send(ship_frame(speed=50.0), dt=dt / 2)
    rig.send({"sc.weapon.ship_shot.count": 1}, dt=dt / 2)


def test_long_burst_settles(rig):
    _on(rig, "calm_fire")
    for _ in range(40):
        _shot_with_frame(rig, 0.05)
    fired = rig.engine.fired("shipgun")
    gaps = np.diff([t for t, _ in fired])
    assert gaps.min() >= 0.08 - 1e-9
    assert fired[0][1] == pytest.approx(0.75) and fired[-1][1] == pytest.approx(0.75 * 0.4)


def test_burst_recovers_after_a_pause(rig):
    _on(rig, "calm_fire")
    for _ in range(30):
        _shot_with_frame(rig, 0.1)
    rig.wait(0.6)
    _shot_with_frame(rig, 1 / 60)
    assert rig.engine.fired("shipgun")[-1][1] == pytest.approx(0.75)


def test_calm_fire_off_is_unchanged(rig):
    for _ in range(40):
        _shot_with_frame(rig, 0.05)
    assert all(s == pytest.approx(0.75) for _, s in rig.engine.fired("shipgun"))


def test_calm_fire_calms_hand_held_fire_too(rig):
    _on(rig, "calm_fire")
    for _ in range(40):
        rig.send({"sc.weapon.shot_fired": 1,
                   "sc.weapon.recoil.x": DEFAULTS["reference"]["recoil"]}, dt=0.1)
    fired = rig.engine.fired("weapon")
    assert fired[0][1] > fired[-1][1]
    assert fired[-1][1] == pytest.approx(0.4 * fired[0][1])


def test_a_crash_that_ends_the_flight_stops_the_hums(rig):
    _on(rig, "steady_ducking")
    for _ in range(10):
        rig.send(ship_frame(demand=50.0, speed=200.0))
    rig.send(ship_frame(demand=50.0, actual=5000.0, speed=200.0))
    rig.send({"sc.actor.heart_rate": 70.0}, dt=0.1)     # a non-frame event: the frames stopped
    assert rig.engine.fired("impact")
    assert rig.engine.level_at("thrust", rig.t) == 0.0 and rig.engine.level_at("speed", rig.t) == 0.0


def test_a_crash_that_ends_the_flight_stops_every_ship_hum(rig, monkeypatch):
    # The list comes from the engine's levels, so a new ship hum stops too.
    monkeypatch.setitem(engine.EFFECTS, "rover", {"kind": "level", "gain": 0.3, "group": "ship",
                                                  "label": "Rover"})
    monkeypatch.setattr(engine, "LEVELS", engine.LEVELS + ("rover",))
    _on(rig, "steady_ducking")
    for _ in range(10):
        rig.send(ship_frame(demand=50.0, speed=200.0))
    rig.send(ship_frame(demand=50.0, actual=5000.0, speed=200.0))
    rig.send({"sc.actor.heart_rate": 70.0}, dt=0.1)
    stopped = {k for k, calls in rig.engine.levels.items() if calls[-1] == (rig.t, 0.0)}
    assert stopped == {"thrust", "speed", "maneuver", "gforce", "idle", "quantum", "wormhole",
                       "vtol", "turret", "rumble", "rover"}       # not EVA thrusters


def test_a_crash_leaves_the_hums_alone_with_the_switch_off(rig):
    for _ in range(10):
        rig.send(ship_frame(demand=50.0, speed=200.0))
    rig.send(ship_frame(demand=50.0, actual=5000.0, speed=200.0))
    rig.send({"sc.actor.heart_rate": 70.0}, dt=0.1)
    assert rig.engine.fired("impact")
    assert rig.engine.level_at("speed", rig.t) > 0.0


def _explosion_grows(rig):
    rig.send(impact(intensity=0.4)); rig.send(impact(intensity=0.6), dt=0.1)


def _crash_grows(rig):
    # Two spikes a couple of frames apart: the same collision, still building.
    for _ in range(10):
        rig.send(ship_frame(speed=50.0))
    for actual in (600.0, 0.0, 3000.0, 0.0):
        rig.send(ship_frame(actual=actual, speed=50.0))


def _crash_then_event8(rig):
    # An event 8 just after the collision played joins it and tops it up.
    for _ in range(10):
        rig.send(ship_frame(speed=50.0))
    rig.send(ship_frame(actual=600.0, speed=50.0))
    rig.send(ship_frame(speed=50.0))
    rig.send(impact(intensity=1.0), dt=0.05)


@pytest.mark.parametrize("effect, grow", [("explosion", _explosion_grows),
                                          ("impact", _crash_grows),
                                          ("impact", _crash_then_event8)],
                         ids=["explosion", "collision", "collision+event8"])
def test_a_top_up_carries_the_new_total_for_its_pitch(rig, effect, grow):
    grow(rig)
    (first, p0), (top, p1) = rig.engine.pitched(effect)
    assert p0 is None and top > 0.0 and p1 == pytest.approx(first + top)


def render_clip(name, monkeypatch, feel_b):
    """Replay a clip through the real engine (4800 Hz, 48-sample blocks);
    returns the engine with `_limit_trace`, the limiter gain after each block."""
    settings = copy.deepcopy(DEFAULTS)
    settings["feel_b"] = feel_b
    clock = [1000.0]
    monkeypatch.setattr(time, "monotonic", lambda: clock[0])
    e = engine.Engine(settings, 4800)
    sink = TelemetrySink(e, settings)
    e._limit_trace = []
    block = 48 / 4800

    def run_to(t):
        while clock[0] + block <= 1000.0 + t:
            clock[0] += block
            e.render(48)
            e._limit_trace.append(e._limit)

    for record in load_clip(name):
        run_to(record["t"])
        clock[0] = 1000.0 + record["t"]
        sink.update(map_event(record))
    return e


def test_busiest_clips_stay_under_the_limiter(monkeypatch):
    for name in ("g_burst", "b_hits"):
        e = render_clip(name, monkeypatch, feel_b={k: True for k in FEEL})
        assert min(e._limit_trace) >= 0.98
