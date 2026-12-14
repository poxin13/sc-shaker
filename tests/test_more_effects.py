"""Boost, the game's own hit rumble, and atmosphere: three values the game sends that had no effect."""
import numpy as np
import pytest

from rig import ship_frame
from shaker import engine
from shaker.settings import DEFAULTS, EFFECTS
from test_engine_levels import SR, owner_settings, run

BOOST, ATMOSPHERE, HIT_RUMBLE = "sc.raw.e4.m41", "sc.raw.e4.m43", "sc.raw.e4.m53"


@pytest.fixture
def clock(monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(engine.time, "monotonic", lambda: now[0])
    return now


@pytest.mark.parametrize("effect, panel, label, on", [
    ("boost", "flight", "Boost", True),
    ("atmosphere", "flight", "Atmosphere", True),
    ("hit_rumble", "weapons", "Hit rumble", False),      # it doubles Incoming hits: off until asked for
])
def test_each_is_a_steady_effect_of_its_own(effect, panel, label, on):
    fx = EFFECTS[effect]
    assert (fx["kind"], fx["group"], fx["panel"], fx["label"]) == ("level", "ship", panel, label)
    assert DEFAULTS["effects"][effect]["on"] is on
    assert effect in engine.LEVELS and effect in engine.LEVEL_PITCH


@pytest.mark.parametrize("effect", ["boost", "atmosphere", "hit_rumble"])
def test_each_can_be_felt(clock, effect):
    s = owner_settings()                       # every effect on, at 50
    x = run(clock, engine.Engine(s, SR), {effect: 0.8}, 2.0)[SR:]
    assert float(np.sqrt(np.mean(x ** 2))) > 0.05


def test_boost_plays_only_while_the_engines_push(rig):
    for _ in range(5):
        rig.send(ship_frame(demand=100.0)); rig.send({BOOST: 1.0}, dt=0.001)
    assert rig.engine.level_at("boost", rig.t) == 1.0
    for _ in range(5):                         # boost held with no throttle, and the gear's pulse on planets
        rig.send(ship_frame(demand=5.0)); rig.send({BOOST: 1.0}, dt=0.001)
    assert rig.engine.level_at("boost", rig.t) == 0.0
    for _ in range(5):
        rig.send(ship_frame(demand=100.0)); rig.send({BOOST: 0.0}, dt=0.001)
    assert rig.engine.level_at("boost", rig.t) == 0.0


def test_hit_rumble_follows_the_games_own_value(rig):
    rig.send(ship_frame()); rig.send({HIT_RUMBLE: 0.3}, dt=0.001)
    assert rig.engine.level_at("hit_rumble", rig.t) == pytest.approx(0.3)
    rig.send({HIT_RUMBLE: 0.0}, dt=0.016)
    assert rig.engine.level_at("hit_rumble", rig.t) == 0.0


def test_atmosphere_follows_the_games_own_value(rig):
    # Recorded: about 0.26 flying fast low down, 0.88 at the height of a re-entry.
    rig.send(ship_frame()); rig.send({ATMOSPHERE: 0.45}, dt=0.001)
    assert rig.engine.level_at("atmosphere", rig.t) == pytest.approx(0.5)
    rig.send({ATMOSPHERE: 0.26}, dt=0.016)
    assert rig.engine.level_at("atmosphere", rig.t) == pytest.approx(0.29, abs=0.005)
    rig.send({ATMOSPHERE: 1.2}, dt=0.016)
    assert rig.engine.level_at("atmosphere", rig.t) == 1.0


def test_a_saved_order_keeps_its_places_and_the_new_hums_follow():
    from shaker.settings import effect_order
    order = effect_order({"order": {"ship": ["gforce", "thrust", "turret", "speed", "idle"]}}, "ship")
    assert order[:5] == ["gforce", "thrust", "turret", "speed", "idle"]
    assert {"boost", "atmosphere", "hit_rumble"} <= set(order[5:])


# ---- touchdown ----

def _land(rig, jolt, gear=1.0, speed=1.0):
    """Sink on the thrusters, meet the ground for one frame, settle: as recorded."""
    for _ in range(10):
        rig.send(ship_frame(actual=9.8, speed=speed, gear=gear, demand=5.0))
    rig.send(ship_frame(actual=9.8 + jolt, speed=0.4, gear=gear, demand=5.0))
    for _ in range(5):
        rig.send(ship_frame(actual=9.8, speed=0.5, gear=gear, demand=5.0))


def test_touchdown_is_an_effect_of_its_own():
    fx = EFFECTS["touchdown"]
    assert (fx["kind"], fx["group"], fx["panel"], fx["label"]) == ("hit", "ship", "systems", "Touchdown")
    assert "touchdown" in engine.HITS


@pytest.mark.parametrize("jolt, strength", [(62.9, 0.70), (38.8, 0.43), (21.0, 0.30)])
def test_a_landing_on_the_gear_thumps_by_how_hard_it_was(rig, jolt, strength):
    _land(rig, jolt)
    assert [s for _, s in rig.engine.fired("touchdown")] == pytest.approx([strength], abs=0.01)
    assert rig.engine.fired("impact") == []


def test_no_touchdown_with_the_gear_up_or_at_speed(rig):
    _land(rig, 62.9, gear=0.0)
    _land(rig, 62.9, speed=100.0)
    assert rig.engine.fired("touchdown") == []


def test_a_hard_landing_on_the_gear_is_a_touchdown_not_a_collision_too(rig):
    _land(rig, 400.0)
    assert [s for _, s in rig.engine.fired("touchdown")] == [1.0]
    assert rig.engine.fired("impact") == []


def test_lifting_off_is_not_a_touchdown(rig):
    # As recorded: the engines take the weight in one frame and the ship starts to move.
    for _ in range(10):
        rig.send(ship_frame(actual=0.0, speed=0.0, gear=1.0, demand=15.0))
    rig.send(ship_frame(actual=24.8, speed=0.39, gear=1.0, demand=15.0))
    for _ in range(5):
        rig.send(ship_frame(actual=24.8, speed=0.6, gear=1.0, demand=15.0))
    assert rig.engine.fired("touchdown") == []
