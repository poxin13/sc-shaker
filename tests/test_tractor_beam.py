"""The tractor beam holds the shot flag up for as long as it is on: a hum of its own, not a stream of kicks."""
from rig import _vec
from shaker import engine
from shaker.settings import DEFAULTS, EFFECTS


def weapon(recoil, flag):
    p = {"sc.weapon.shot_fired": flag}
    _vec(p, "sc.weapon.recoil", 0.0, recoil, 0.0)
    return p


def test_the_tractor_beam_is_an_effect_of_its_own():
    fx = EFFECTS["tractor"]
    assert (fx["kind"], fx["group"], fx["panel"], fx["label"]) == ("level", "foot", "foot", "Tractor beam")
    assert DEFAULTS["effects"]["tractor"] == {"gain": 0.15, "on": True}
    assert "tractor" in engine.LEVELS and "tractor" in engine.LEVEL_PITCH
    order = list(EFFECTS)
    assert order.index("tractor") == order.index("weapon") + 1          # next to Your weapons


def test_a_held_beam_hums_and_does_not_kick(rig):
    for _ in range(5):
        rig.send(weapon(0.0, 0))
    for i in range(120):                                               # two seconds, held
        rig.send(weapon(0.011 + 0.021 * min(1, i / 4) - 0.01 * (i > 6), 1))
    assert len(rig.engine.fired("weapon")) <= 1                       # at most a click as it takes hold
    assert rig.engine.level_at("tractor", rig.t) > 0.3


def test_letting_go_of_the_beam_stops_the_hum(rig):
    for _ in range(60):
        rig.send(weapon(0.018, 1))
    rig.send(weapon(0.0, 0))
    assert rig.engine.level_at("tractor", rig.t) == 0.0


def test_gunfire_still_kicks_once_a_shot_and_plays_no_beam(rig):
    for shot in range(10):                                             # a shot flagged every 6 frames
        rig.send(weapon(0.012, 1))
        for k in range(5):
            rig.send(weapon(0.012 * 0.6 ** (k + 1), 0))
    assert len(rig.engine.fired("weapon")) == 10
    assert not any(level for _, level in rig.engine.levels.get("tractor", []))
