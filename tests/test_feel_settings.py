"""The A/B feel switches, the hum cap and the priority order, as settings."""
from __future__ import annotations

import pytest

from shaker.settings import DEFAULT_ORDER, EFFECTS, FEEL, Settings, effect_order
from test_update_wiring import make_app


def test_defaults(tmp_path):
    d = Settings(tmp_path / "shaker.json").data
    assert d["feel_b"] == {k: False for k in FEEL} and len(FEEL) == 9
    assert d["hum_cap"] == 3
    assert d["order"]["ship"][:8] == ["shipgun", "missile", "explosion", "impact",
                                      "hit_taken", "gforce", "maneuver", "thrust"]
    assert set(d["order"]["ship"]) == {k for k, v in EFFECTS.items() if v["group"] == "ship"}


def test_switches_merge(tmp_path):
    s = Settings(tmp_path / "shaker.json")
    s.update({"feel_b": {"hit_rumble": 1, "bogus": True}})
    assert s.data["feel_b"]["hit_rumble"] is True and "bogus" not in s.data["feel_b"]


def test_gun_ducking_default_and_clamped(tmp_path):
    s = Settings(tmp_path / "shaker.json")
    assert s.data["gun_ducking"] == 0.0
    for given, kept in ((0.4, 0.4), (-1, 0.0), (2, 1.0), ("x", 1.0)):
        s.update({"gun_ducking": given})
        assert s.data["gun_ducking"] == kept


@pytest.mark.parametrize("given, kept", [(0, 1), (9, 6), (2.6, 3), ("x", 3), (None, 3)])
def test_hum_cap_clamped(tmp_path, given, kept):
    s = Settings(tmp_path / "shaker.json")
    s.update({"hum_cap": given})
    assert s.data["hum_cap"] == kept


def test_order_is_completed_and_cleaned(tmp_path):
    s = Settings(tmp_path / "shaker.json")
    s.update({"order": {"ship": ["speed", "gforce", "speed", "nope", "weapon"], "moon": ["x"], "foot": 3}})
    ship = s.data["order"]["ship"]
    assert ship[:2] == ["speed", "gforce"] and len(ship) == len(set(ship))
    assert set(ship) == {k for k, v in EFFECTS.items() if v["group"] == "ship"}
    assert "moon" not in s.data["order"] and s.data["order"]["foot"] == DEFAULT_ORDER["foot"]


def test_effect_order_without_saved_order():
    assert effect_order({}, "ship") == DEFAULT_ORDER["ship"]
    assert effect_order({}, "moon") == []


@pytest.mark.parametrize("group", ["ship", "ground"])
def test_an_effect_without_a_default_place_comes_last(monkeypatch, group):
    # A new level effect, in a section that exists or in one still to come.
    monkeypatch.setitem(EFFECTS, "rover", {"kind": "level", "gain": 0.3, "group": group,
                                           "label": "Rover"})
    for saved in ({}, {"order": {group: ["rover"]}}):
        order = effect_order(saved, group)
        assert "rover" in order and len(order) == len(set(order))
        assert set(order) == {k for k, v in EFFECTS.items() if v["group"] == group}
    assert effect_order({}, group) == DEFAULT_ORDER.get(group, []) + ["rover"]


def test_old_file_gets_the_new_keys(tmp_path):
    p = tmp_path / "shaker.json"
    p.write_text('{"master": 0.5}', encoding="utf8")
    d = Settings(p).data
    assert d["master"] == 0.5 and d["hum_cap"] == 3 and not any(d["feel_b"].values())


def test_feel_meta(tmp_path, monkeypatch):
    app = make_app(tmp_path, monkeypatch)
    assert [r["id"] for r in app.feel_meta()] == list(FEEL)
