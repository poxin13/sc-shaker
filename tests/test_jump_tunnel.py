"""Jump points (the gate: approach, entry, exit) and Jump tunnel (inside) have sliders of their own."""
import copy
import json

import numpy as np
import pytest

from rig import ship_frame
from shaker import engine
from shaker.settings import DEFAULTS, EFFECTS, Settings, effect_order
from test_engine_levels import SR, N, owner_settings, run

APPROACH, ENTRY, TUNNEL = "sc.raw.e4.m54", "sc.raw.e4.m55", "sc.raw.e4.m56"


@pytest.fixture
def clock(monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(engine.time, "monotonic", lambda: now[0])
    return now


def test_the_tunnel_is_an_effect_of_its_own():
    assert EFFECTS["wormhole"]["label"] == "Jump points"
    tunnel = EFFECTS["wormhole_tunnel"]
    assert (tunnel["kind"], tunnel["group"], tunnel["panel"], tunnel["label"]) == (
        "level", "ship", "flight", "Jump tunnel")
    assert DEFAULTS["effects"]["wormhole_tunnel"] == DEFAULTS["effects"]["wormhole"]
    assert {"wormhole", "wormhole_tunnel"} <= set(engine.LEVELS) & set(engine.HITS)


def test_the_gate_drives_jump_points_and_the_tunnel_drives_jump_tunnel(rig):
    for _ in range(5):
        rig.send({**ship_frame(speed=50.0), APPROACH: 0.2, TUNNEL: 0.0})
    assert rig.engine.level_at("wormhole", rig.t) == pytest.approx(0.14)      # 0.2, weighted 0.7
    assert rig.engine.level_at("wormhole_tunnel", rig.t) == 0.0
    for _ in range(5):
        rig.send({**ship_frame(speed=50.0), APPROACH: 0.0, ENTRY: 0.0, TUNNEL: 0.6})
    assert rig.engine.level_at("wormhole", rig.t) == 0.0
    assert rig.engine.level_at("wormhole_tunnel", rig.t) == pytest.approx(0.6)


@pytest.mark.parametrize("fields, buffet, other", [
    ({ENTRY: 0.9, TUNNEL: 0.1}, "wormhole", "wormhole_tunnel"),     # the shove into the mouth
    ({ENTRY: 0.0, TUNNEL: 0.6}, "wormhole_tunnel", "wormhole"),     # turbulence inside
])
def test_a_buffet_goes_with_the_part_of_the_jump_it_is_in(rig, fields, buffet, other):
    for _ in range(10):
        rig.send({**ship_frame(speed=50.0), **fields})
    for _ in range(20):
        rig.send({**ship_frame(actual=600.0, speed=50.0), **fields})   # pushed for 20 frames
    assert rig.engine.fired(buffet) and not rig.engine.fired(other)


def test_jump_tunnel_switched_off_leaves_only_the_gate(clock):
    s = owner_settings()
    s["effects"]["wormhole_tunnel"]["on"] = False
    e = engine.Engine(s, SR)
    e.trigger("wormhole_tunnel", 0.6)
    both = run(clock, e, {"wormhole": 0.8, "wormhole_tunnel": 0.8}, 1.5)
    gate = run(clock, engine.Engine(owner_settings(), SR), {"wormhole": 0.8}, 1.5)
    assert np.allclose(both, gate)


def test_jump_points_switched_off_leaves_only_the_tunnel(clock):
    s = owner_settings()
    s["effects"]["wormhole"]["on"] = False
    e = engine.Engine(s, SR)
    e.trigger("wormhole", 0.6)
    both = run(clock, e, {"wormhole": 0.8, "wormhole_tunnel": 0.8}, 1.5)
    tunnel = run(clock, engine.Engine(owner_settings(), SR), {"wormhole_tunnel": 0.8}, 1.5)
    assert np.allclose(both, tunnel)


@pytest.mark.parametrize("had_quantum_hum", [False, True], ids=["0.4.0 file", "0.4.1 file"])
def test_a_file_from_before_gives_the_tunnel_jump_points_level_and_place(tmp_path, had_quantum_hum):
    old = copy.deepcopy(DEFAULTS)
    del old["effects"]["wormhole_tunnel"]
    if not had_quantum_hum:
        del old["effects"]["quantum_hum"]
    old["effects"]["wormhole"] = {"gain": 0.3, "on": False}
    old["order"]["ship"] = [k for k in old["order"]["ship"] if k != "wormhole_tunnel"]
    path = tmp_path / "shaker.json"
    path.write_text(json.dumps(old), encoding="utf8")
    d = Settings(path).data
    assert d["effects"]["wormhole_tunnel"] == {"gain": 0.3, "on": False}
    assert d["order"]["ship"].index("wormhole_tunnel") == d["order"]["ship"].index("wormhole") + 1


def test_moving_jump_points_leaves_the_tunnel_alone(tmp_path):
    s = Settings(tmp_path / "shaker.json")
    s.update({"effects": {"wormhole": {"gain": 0.9, "on": False}}})
    assert s.data["effects"]["wormhole_tunnel"] == DEFAULTS["effects"]["wormhole_tunnel"]


def test_a_saved_order_without_the_tunnel_puts_it_after_jump_points():
    order = effect_order({"order": {"ship": ["wormhole", "shipgun"]}}, "ship")
    assert order[:3] == ["wormhole", "wormhole_tunnel", "shipgun"]


@pytest.mark.parametrize("surge", ["wormhole", "wormhole_tunnel"])
def test_a_jump_surge_is_about_as_strong_as_the_other_hums(clock, surge):
    def strength(effect):
        x = run(clock, engine.Engine(owner_settings(), SR), {effect: 0.8}, 3.0)[SR:]
        return float(np.sqrt(np.mean(x ** 2)))
    assert 0.6 <= strength(surge) / strength("quantum_hum") <= 1.25


@pytest.mark.parametrize("buffet", ["wormhole", "wormhole_tunnel"])
def test_a_buffet_pushes_the_surge_down_like_a_collision(clock, buffet):
    e = engine.Engine(owner_settings(), SR)
    run(clock, e, {buffet: 0.8}, 1.0)
    e.trigger(buffet, 0.6)
    dips = []
    for _ in range(int(0.2 * SR / N)):
        run(clock, e, {buffet: 0.8}, N / SR)
        dips.append(e._duck)
    assert min(dips) < 0.8
