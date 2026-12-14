"""The tractor beam holds the shot flag up for as long as it is on: a hum of its own, not a stream of kicks."""
import pytest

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
    assert order.index("tractor") == order.index("weapon") + 2          # after Your weapons and Beam weapons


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


# A beam weapon, frame by frame, as recorded: the flag stays up, and the reading stays high with a
# ripple of about ten a second that never falls near zero.
BEAM_START = [0.0121, 0.0332, 0.0298, 0.0212, 0.0214, 0.0302, 0.0329, 0.0341, 0.0268, 0.0488, 0.0463,
              0.0386, 0.0399, 0.0503, 0.0545, 0.0334, 0.0548, 0.0522, 0.0442, 0.0451, 0.0549, 0.0586]
BEAM_CYCLE = [0.0473, 0.0688, 0.0656, 0.0567, 0.0567, 0.0658, 0.0685]
# The tractor beam with nothing heavy in it: a small bump as it comes on, then next to nothing.
LIGHT_TRACTOR = [0.0098, 0.0163, 0.0193, 0.0191, 0.0160, 0.0112, 0.0060, 0.0021, 0.0013, 0.0010, 0.0003,
                 0.0003, 0.0035, 0.0056, 0.0066, 0.0065, 0.0055, 0.0039, 0.0023, 0.0011] + [0.0004] * 60


def test_beam_weapons_are_an_effect_of_their_own():
    fx = EFFECTS["beam"]
    assert (fx["kind"], fx["group"], fx["panel"], fx["label"]) == ("level", "foot", "foot", "Beam weapons")
    order = list(EFFECTS)
    assert order.index("beam") == order.index("weapon") + 1 and order.index("tractor") == order.index("beam") + 1


def test_a_beam_weapon_rumbles_on_its_own_slider_and_does_not_kick(rig):
    for _ in range(5):
        rig.send(weapon(0.0, 0))
    for value in BEAM_START + BEAM_CYCLE * 10:
        rig.send(weapon(value, 1), dt=0.014)
    assert len(rig.engine.fired("weapon")) == 1                        # a click as it starts
    assert rig.engine.level_at("beam", rig.t) > 0.6
    assert not any(level for _, level in rig.engine.levels.get("tractor", []))
    rig.send(weapon(0.065, 0), dt=0.014)                               # let go: the rumble stops
    assert rig.engine.level_at("beam", rig.t) == 0.0


def test_a_tractor_beam_holding_nothing_still_hums_softly(rig):
    for _ in range(5):
        rig.send(weapon(0.0, 0))
    for value in LIGHT_TRACTOR:
        rig.send(weapon(value, 1), dt=0.014)
    assert len(rig.engine.fired("weapon")) == 1
    assert rig.engine.level_at("tractor", rig.t) == pytest.approx(0.3)
    assert not any(level for _, level in rig.engine.levels.get("beam", []))


def test_a_beam_weapon_rumbles_within_a_fifth_of_a_second(rig):
    for _ in range(5):
        rig.send(weapon(0.0, 0))
    start = rig.t
    for value in BEAM_START:
        rig.send(weapon(value, 1), dt=0.014)
    first = min(t for t, level in rig.engine.levels.get("beam", [(9e9, 1)]) if level > 0)
    assert first - start <= 0.2
