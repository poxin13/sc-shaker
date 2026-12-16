"""Quantum travel's two thumps and the hum in between have sliders of their own."""
import copy
import json

import numpy as np
import pytest

from shaker import engine
from shaker.settings import DEFAULTS, EFFECTS, Settings, effect_order
from test_engine_levels import SR, N, owner_settings, run


@pytest.fixture
def clock(monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(engine.time, "monotonic", lambda: now[0])
    return now


def rms(x):
    return float(np.sqrt(np.mean(np.square(x))))


def test_the_hum_is_an_effect_of_its_own():
    assert (EFFECTS["quantum"]["kind"], EFFECTS["quantum"]["label"]) == ("hit", "Quantum travel")
    hum = EFFECTS["quantum_hum"]
    assert (hum["kind"], hum["group"], hum["panel"], hum["label"]) == ("level", "ship", "flight", "Quantum hum")
    assert DEFAULTS["effects"]["quantum_hum"]["on"] is False     # a long hum: off until asked for
    assert "quantum_hum" in engine.LEVELS and "quantum" not in engine.LEVELS


def _jump(clock, s, hum=1.0):
    """The wind-up, 3 s in quantum, the drop-out: the sound of each part."""
    e = engine.Engine(s, SR)
    levels = {"quantum_hum": hum} if hum else {}
    e.trigger("quantum", 1.0)
    up = run(clock, e, levels, 0.6)
    travel = run(clock, e, levels, 3.0)
    e.trigger("quantum", 1.0, variant="exit")
    out = run(clock, e, {}, 0.5)
    return up, travel, out


def test_the_hum_switched_off_keeps_both_thumps(clock):
    s = owner_settings()
    s["effects"]["quantum_hum"]["on"] = False
    up, travel, out = _jump(clock, s)
    assert np.array_equal(travel, _jump(clock, owner_settings(), hum=0)[1])   # the hum adds nothing
    assert rms(up) > 0.05 and rms(out) > 0.05


def test_quantum_travel_switched_off_keeps_only_the_hum(clock):
    s = owner_settings()
    s["effects"]["quantum"]["on"] = False
    up, travel, out = _jump(clock, s, hum=0)
    assert rms(up) == rms(travel) == rms(out) == 0.0                         # no thumps at all
    assert rms(_jump(clock, s)[1][int(1.5 * SR):]) > 0.05                    # the hum still plays


def test_the_hum_follows_its_own_slider(clock):
    quiet, loud = owner_settings(), owner_settings()
    quiet["effects"]["quantum_hum"]["gain"] = 0.25
    loud["effects"]["quantum"]["gain"] = 0.05        # Quantum travel's slider plays no part
    hum = lambda s: rms(_jump(clock, s)[1][int(1.5 * SR):])
    assert hum(quiet) == pytest.approx(hum(loud) / 2, rel=0.1)


def test_a_file_from_before_gives_the_hum_quantum_travels_level_and_place(tmp_path):
    old = copy.deepcopy(DEFAULTS)
    del old["effects"]["quantum_hum"]
    old["effects"]["quantum"] = {"gain": 0.4, "on": False}
    old["order"]["ship"] = [k for k in old["order"]["ship"] if k != "quantum_hum"]
    path = tmp_path / "shaker.json"
    path.write_text(json.dumps(old), encoding="utf8")
    d = Settings(path).data
    assert d["effects"]["quantum_hum"] == {"gain": 0.4, "on": False}
    assert d["order"]["ship"].index("quantum_hum") == d["order"]["ship"].index("quantum") + 1


def test_moving_quantum_travel_leaves_the_hum_alone(tmp_path):
    s = Settings(tmp_path / "shaker.json")
    s.update({"effects": {"quantum": {"gain": 0.9, "on": False}}})
    assert s.data["effects"]["quantum_hum"] == DEFAULTS["effects"]["quantum_hum"]


def test_a_saved_order_without_the_hum_puts_it_after_quantum_travel():
    order = effect_order({"order": {"ship": ["quantum", "shipgun", "gforce"]}}, "ship")
    assert order[:4] == ["quantum", "quantum_hum", "shipgun", "gforce"]
