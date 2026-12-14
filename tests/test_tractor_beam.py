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


# One shot of a full-auto burst, frame by frame, as recorded: the flag stays up for the whole burst.
SHOT = [0.0127, 0.0175, 0.0259, 0.0193, 0.0068, 0.0006, 0.0001]
SHOT_ON_TOP = [0.0099, 0.0126, 0.0172, 0.0133, 0.0063, 0.0031, 0.0028]     # before the last has died away


def test_full_auto_fire_kicks_once_a_shot_and_is_no_beam(rig):
    for _ in range(5):
        rig.send(weapon(0.0, 0))
    for value in SHOT + SHOT + SHOT_ON_TOP + SHOT_ON_TOP + SHOT:
        rig.send(weapon(value, 1), dt=0.014)
    for value in (0.0052, 0.0072, 0.0106, 0.0078, 0.0027, 0.0005):          # the last shot, flag already down
        rig.send(weapon(value, 0), dt=0.014)
    assert len(rig.engine.fired("weapon")) == 6
    assert not any(level for _, level in rig.engine.levels.get("tractor", []))


def test_the_beam_hums_once_no_shot_has_come_for_a_moment(rig):
    for i in range(60):
        rig.send(weapon(0.018, 1), dt=0.016)
    levels = rig.engine.levels.get("tractor", [])
    first = min(t for t, level in levels if level > 0)
    assert 0.25 <= first - (rig.t - 60 * 0.016) <= 0.45
