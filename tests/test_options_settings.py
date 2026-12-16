"""The options that came out of the A/B test, the hum cap, panels and the priority order."""
from __future__ import annotations

import json
import urllib.error
import urllib.request

import pytest

from shaker import web
from shaker.settings import DEFAULT_ORDER, EFFECTS, OPTIONS, Settings, effect_order
from test_update_wiring import make_app


def test_option_defaults(tmp_path):
    d = Settings(tmp_path / "shaker.json").data
    assert {k: d[k] for k in OPTIONS} == {"size_pitch": True, "g_drop": True,
        "steady_maneuver": True, "rough_thrust": True, "cut_through": False}
    assert d["hum_cap"] == 0 and d["gun_ducking"] == 0.25 and "feel_b" not in d


def test_order_defaults(tmp_path):
    d = Settings(tmp_path / "shaker.json").data
    assert d["order"]["ship"][:8] == ["shipgun", "missile", "explosion", "impact",
                                      "hit_taken", "gforce", "maneuver", "thrust"]
    assert set(d["order"]["ship"]) == {k for k, v in EFFECTS.items() if v["group"] == "ship"}


def test_options_merge(tmp_path):
    s = Settings(tmp_path / "shaker.json")
    s.update({"size_pitch": 0, "cut_through": 1, "bogus": True})
    assert s.data["size_pitch"] is False and s.data["cut_through"] is True and "bogus" not in s.data


def test_gun_ducking_default_and_clamped(tmp_path):
    s = Settings(tmp_path / "shaker.json")
    assert s.data["gun_ducking"] == 0.25
    for given, kept in ((0.4, 0.4), (-1, 0.0), (2, 1.0), ("x", 1.0)):
        s.update({"gun_ducking": given})
        assert s.data["gun_ducking"] == kept


@pytest.mark.parametrize("given, kept", [(0, 0), (9, 6), (2.6, 3), (-1, 0), ("x", 0), (None, 0)])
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


def test_test_build_file_takes_the_new_defaults(tmp_path):
    path = tmp_path / "shaker.json"
    path.write_text(json.dumps({
        "feel_b": {"size_pitch": False, "cut_through": True, "fewer_at_once": False, "steady_ducking": True},
        "hum_cap": 3, "ducking": 0.0, "gun_ducking": 0.25,
        "effects": {"gforce": {"gain": 0.8, "on": False}},
        "order": {"ship": ["thrust", "gforce"]}}), encoding="utf8")
    d = Settings(path).data
    assert d["size_pitch"] is True and d["cut_through"] is False and d["hum_cap"] == 0
    assert d["ducking"] == 0.0 and d["gun_ducking"] == 0.25
    assert d["effects"]["gforce"] == {"gain": 0.8, "on": False}
    assert d["order"]["ship"][:2] == ["thrust", "gforce"] and "feel_b" not in d


def test_030_file_gets_the_defaults(tmp_path):
    path = tmp_path / "shaker.json"
    path.write_text(json.dumps({"ducking": 0.4, "effects": {"gforce": {"gain": 0.5}}}), encoding="utf8")
    d = Settings(path).data
    assert {k: d[k] for k in OPTIONS} == {"size_pitch": True, "g_drop": True,
        "steady_maneuver": True, "rough_thrust": True, "cut_through": False}
    assert d["hum_cap"] == 0 and d["ducking"] == 0.4 and d["effects"]["gforce"]["gain"] == 0.5


def test_options_in_a_new_file_are_kept(tmp_path):
    path = tmp_path / "shaker.json"
    path.write_text(json.dumps({"size_pitch": False, "cut_through": True, "hum_cap": 2}), encoding="utf8")
    d = Settings(path).data
    assert d["size_pitch"] is False and d["cut_through"] is True and d["hum_cap"] == 2


def test_every_effect_has_a_panel():
    panels = {k: v["panel"] for k, v in EFFECTS.items()}
    assert {k for k, p in panels.items() if p == "weapons"} == {"shipgun", "missile", "countermeasure", "explosion", "impact", "hit_taken", "hit_rumble", "turret"}
    assert {k for k, p in panels.items() if p == "flight"} == {"gforce", "maneuver", "thrust", "boost", "speed", "atmosphere", "vtol", "quantum", "quantum_hum",
                                                           "wormhole", "wormhole_tunnel"}
    assert {k for k, p in panels.items() if p == "systems"} == {"idle", "power", "gear", "touchdown", "ship"}
    assert {k for k, p in panels.items() if p == "foot"} == {k for k, v in EFFECTS.items() if v["group"] == "foot"}


def test_new_labels():
    assert {k: EFFECTS[k]["label"] for k in ("missile", "impact", "hit_taken", "maneuver", "speed", "vtol",
            "wormhole", "power", "ship", "weapon", "landing", "eva")} == {
        "missile": "Missile launches", "impact": "Collisions", "hit_taken": "Incoming hits",
        "maneuver": "Turning", "speed": "Speed", "vtol": "VTOL thrusters", "wormhole": "Jump points",
        "power": "Power up and down", "ship": "Seats and flight mode", "weapon": "Your weapons",
        "landing": "Jump landings", "eva": "Suit thrusters"}


def _get(app, path):
    httpd = web.serve(app, "127.0.0.1", 0)
    try:
        url = f"http://127.0.0.1:{httpd.server_address[1]}{path}"
        try:
            with urllib.request.urlopen(url, timeout=10) as r:
                return r.status
        except urllib.error.HTTPError as e:
            return e.code
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_meta_has_panels_and_the_feel_endpoint_is_gone(tmp_path, monkeypatch):
    app = make_app(tmp_path, monkeypatch)
    meta = app.meta()
    assert meta and all(item["panel"] in ("weapons", "flight", "systems", "foot") for item in meta)
    assert not hasattr(app, "feel_meta")
    assert _get(app, "/api/feel") == 404


def test_update_with_a_test_build_patch_keeps_options(tmp_path):
    s = Settings(tmp_path / "shaker.json")
    s.update({"feel_b": {"size_pitch": False}, "hum_cap": 3, "size_pitch": False,
              "cut_through": True, "effects": {"gforce": {"gain": 0.7}}})
    d = s.data
    assert d["hum_cap"] == 0 and d["size_pitch"] is True and d["cut_through"] is False
    assert d["effects"]["gforce"]["gain"] == 0.7 and "feel_b" not in d


def test_hum_low_default_and_clamped(tmp_path):
    s = Settings(tmp_path / "shaker.json")
    assert s.data["hum_low"] == 0.0
    for given, kept in ((27, 27.0), (-5, 0.0), (500, 120.0), ("x", 120.0), (None, 120.0)):
        s.update({"hum_low": given})
        assert s.data["hum_low"] == kept


def test_files_without_hum_low_load_with_zero(tmp_path):
    p = tmp_path / "shaker.json"
    p.write_text(json.dumps({"band_low": 24, "centre": 29}))
    assert Settings(p).data["hum_low"] == 0.0


def test_defaults_are_the_slider_levels_tuned_on_the_tested_rig():
    from shaker.settings import DEFAULTS as d
    levels = {"shipgun": 0.35, "missile": 0.75, "countermeasure": 0.35, "explosion": 0.60, "impact": 0.85,
              "hit_taken": 0.90, "hit_rumble": 0.25, "thrust": 0.20, "boost": 0.08, "speed": 0.08,
              "atmosphere": 0.10, "maneuver": 0.20, "gforce": 0.30, "idle": 0.18, "quantum": 0.55,
              "quantum_hum": 0.15, "wormhole": 0.65, "wormhole_tunnel": 0.30, "power": 0.25, "gear": 0.50,
              "touchdown": 0.50, "vtol": 0.20, "turret": 0.15, "ship": 0.35, "weapon": 0.35, "beam": 0.35,
              "tractor": 0.15, "footstep": 0.19, "landing": 0.35, "eva": 0.15, "heartbeat": 0.22}
    assert {k: v["gain"] for k, v in d["effects"].items()} == levels
    assert {k for k, v in d["effects"].items() if not v["on"]} == {"speed", "idle", "footstep", "heartbeat", "hit_rumble",
                                                                          "quantum_hum", "landing"}
    assert (d["master"], d["ducking"], d["gun_ducking"]) == (0.95, 0.50, 0.25)
    # the frequencies depend on the seat, so they stay a starting point; the hum cap stays off
    assert (d["band_low"], d["band_high"], d["centre"], d["hum_low"], d["hum_cap"]) == (22.0, 70.0, 31.0, 0.0, 0)
