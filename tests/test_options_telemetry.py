"""Telemetry behaviour: hits thud, shots keep full strength, a crash silences the hums."""
from __future__ import annotations

import copy
import time

import pytest

from rig import impact, load_clip, ship_frame, replay
from scapi.mapping import map_event
from shaker import engine
from shaker.settings import DEFAULTS
from shaker.telemetry import TelemetrySink

# Switch names of the finished A/B test; settings no longer know them.
FEEL = ("hit_rumble", "size_pitch", "g_drop", "steady_maneuver", "rough_thrust",
        "cut_through", "calm_fire", "fewer_at_once", "steady_ducking")


def test_a_leftover_hit_rumble_switch_does_nothing(monkeypatch):
    plain = replay("b_hits", monkeypatch)
    s = copy.deepcopy(DEFAULTS); s["feel_b"] = {"hit_rumble": True}
    old = replay("b_hits", monkeypatch, s)
    assert old.engine.fired("hit_taken") == plain.engine.fired("hit_taken")
    assert "rumble" not in old.engine.levels


def test_a_leftover_calm_fire_switch_does_nothing(monkeypatch):
    s = copy.deepcopy(DEFAULTS); s["feel_b"] = {"calm_fire": True}
    rig = replay("g_burst", monkeypatch, s)
    assert [st for _, e, st, _ in rig.engine.triggers if e == "shipgun"] == [0.75] * 19


def test_a_crash_that_ends_the_flight_stops_the_hums(rig):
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
    for _ in range(10):
        rig.send(ship_frame(demand=50.0, speed=200.0))
    rig.send(ship_frame(demand=50.0, actual=5000.0, speed=200.0))
    rig.send({"sc.actor.heart_rate": 70.0}, dt=0.1)
    stopped = {k for k, calls in rig.engine.levels.items() if calls[-1] == (rig.t, 0.0)}
    assert stopped == {"thrust", "speed", "maneuver", "gforce", "idle", "quantum", "wormhole",
                       "vtol", "turret", "rumble", "rover"}       # not EVA thrusters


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
