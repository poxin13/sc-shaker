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
    rig.send(ship_frame()); rig.send({ATMOSPHERE: 0.15}, dt=0.001)       # 0.3 is about the most seen
    assert rig.engine.level_at("atmosphere", rig.t) == pytest.approx(0.5)
    rig.send({ATMOSPHERE: 0.6}, dt=0.016)
    assert rig.engine.level_at("atmosphere", rig.t) == 1.0


def test_a_saved_order_keeps_its_places_and_the_new_hums_follow():
    from shaker.settings import effect_order
    order = effect_order({"order": {"ship": ["gforce", "thrust", "turret", "speed", "idle"]}}, "ship")
    assert order[:5] == ["gforce", "thrust", "turret", "speed", "idle"]
    assert {"boost", "atmosphere", "hit_rumble"} <= set(order[5:])
