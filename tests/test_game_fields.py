"""Hits sized by their damage, gun kicks by the gun, countermeasures and remote turrets."""
import pytest

from rig import gun, hit, recoil, ship_frame
from shaker.settings import DEFAULTS, EFFECTS

ROLE = "sc.raw.e10.m38"       # 0 on foot, 1 pilot, 2 operating a turret, 3 seated


# ---- incoming hits ----

def test_a_hit_is_sized_by_its_damage_not_by_where_it_lands(rig):
    rig.send(hit(shield=0.0115, where=3.0)); rig.send(hit(shield=0.0115, where=15.0), dt=0.2)
    near, far = [s for _, s in rig.engine.fired("hit_taken")]
    assert near == far == pytest.approx(0.555, abs=0.005)


def test_a_hull_hit_lands_harder_and_deeper_than_the_same_hit_on_shields(rig):
    rig.send(hit(hull=0.0100))                       # the hull's total so far: its size is unknown
    rig.send(hit(hull=0.0300), dt=0.2)               # 0.02 more
    rig.send(hit(shield=0.02), dt=0.2)               # the same 0.02, on shields
    (_, _), (hull, hull_pitch), (shield, shield_pitch) = rig.engine.pitched("hit_taken")
    assert hull == pytest.approx(min(1.0, 1.25 * shield)) and hull > shield
    assert hull_pitch == 1.0 and (shield_pitch is None or shield_pitch < 1.0)


def test_hull_totals_are_followed_one_part_at_a_time(rig):
    # Two parts taking hits in turn, as recorded: each total only ever rises.
    for total in (0.01195, 0.00711, 0.01264, 0.00765):
        rig.send(hit(hull=total), dt=0.2)
    sizes = [s for _, s in rig.engine.fired("hit_taken")]
    assert sizes[2] == sizes[3] == pytest.approx(1.25 * 0.25)        # 0.0007 and 0.0005 more: light


def test_a_stronger_hit_right_behind_a_weak_one_tops_it_up(rig):
    rig.send(hit(shield=0.0005)); rig.send(hit(shield=0.05), dt=0.03)
    assert sum(s for _, s in rig.engine.fired("hit_taken")) == pytest.approx(1.0)


# ---- ship guns ----

@pytest.mark.parametrize("size, strength", [(0.0297, 0.75), (0.0306, 0.75), (0.125, 1.0), (0.0039, 0.68)])
def test_a_gun_kicks_by_its_size(rig, size, strength):
    rig.send(ship_frame()); rig.send(gun(size))
    assert [s for _, s in rig.engine.fired("shipgun")] == pytest.approx([strength], abs=0.005)


def test_guns_firing_together_kick_as_the_biggest_of_them(rig):
    rig.send(ship_frame())
    rig.send(gun(0.0039), dt=0.001); rig.send(gun(0.125), dt=0.001)
    assert sum(s for _, s in rig.engine.fired("shipgun")) == pytest.approx(1.0, abs=0.005)


def test_a_gun_without_a_size_kicks_as_before(rig):
    rig.send(ship_frame()); rig.send({"sc.weapon.ship_shot.count": 1})
    assert [s for _, s in rig.engine.fired("shipgun")] == [0.75]


# ---- countermeasures ----

def test_countermeasures_are_an_effect_of_their_own():
    fx = EFFECTS["countermeasure"]
    assert (fx["kind"], fx["group"], fx["panel"], fx["label"]) == ("hit", "ship", "weapons", "Countermeasures")
    assert DEFAULTS["effects"]["countermeasure"] == {"gain": 0.35, "on": True}


def test_a_countermeasure_is_not_a_gun_shot(rig):
    rig.send(ship_frame()); rig.send(gun(size=1.0, kind=2))
    assert rig.engine.fired("shipgun") == [] and len(rig.engine.fired("countermeasure")) == 1


def test_a_countermeasure_does_not_swallow_the_next_gun_shot(rig):
    rig.send(ship_frame()); rig.send(gun(1.0, kind=2)); rig.send(gun(0.03), dt=0.005)
    assert len(rig.engine.fired("shipgun")) == 1


# ---- remote turrets ----

def test_a_remote_turret_kicks_on_the_shot_flag(rig):
    # A remote turret station posts no per-shot event, only the recoil stream's flag.
    for i in range(30):
        rig.send({**ship_frame(), ROLE: 2}, dt=0.008)
        rig.send(recoil(0.01, flag=1 if i % 10 == 0 else 0), dt=0.008)
    assert [s for _, s in rig.engine.fired("shipgun")] == [0.75, 0.75, 0.75]
    assert rig.engine.fired("weapon") == []


def test_a_manned_turret_kicks_once_a_shot(rig):
    # It posts the per-shot event and raises the flag: still one kick, sized by the gun.
    for i in range(30):
        rig.send({**ship_frame(), ROLE: 2}, dt=0.006)
        shot = i % 10 == 0
        rig.send(recoil(0.01, flag=1 if shot else 0), dt=0.005)
        if shot:
            rig.send(gun(0.125), dt=0.005)
    assert sum(s for _, s in rig.engine.fired("shipgun")) == pytest.approx(3.0, abs=0.01)


def test_a_pilots_shot_flag_does_not_kick(rig):
    for i in range(20):
        rig.send({**ship_frame(), ROLE: 1}, dt=0.008)
        rig.send(recoil(0.01, flag=1 if i % 10 == 0 else 0), dt=0.008)
    assert rig.engine.fired("shipgun") == [] and rig.engine.fired("weapon") == []


def test_one_launch_is_one_thump(rig):
    # As recorded: each launch posts the event twice, a moment apart.
    rig.send(ship_frame())
    for _ in range(3):
        rig.send(gun(1.0, kind=2), dt=0.5); rig.send(gun(1.0, kind=2), dt=0.002)
    assert [s for _, s in rig.engine.fired("countermeasure")] == [1.0, 1.0, 1.0]


# ---- whose shot it is ----

def test_another_gun_on_the_ship_does_not_kick_while_you_walk_inside_it(rig):
    # Recorded on foot inside a ship whose point defence was firing: no ship frame, a per-shot event.
    for _ in range(20):
        rig.send(recoil(0.0, flag=0), dt=0.008); rig.send(gun(0.0006), dt=0.008)
    assert rig.engine.fired("weapon") == [] and rig.engine.fired("shipgun") == []


def test_in_a_turret_only_your_own_shots_kick(rig):
    # The ship's other guns post the same event with your shot flag down.
    start = end = 0.0
    for i in range(90):
        rig.send({**ship_frame(), ROLE: 2}, dt=0.006)
        mine = 30 <= i < 60
        if i == 30:
            start = rig.t
        rig.send(recoil(0.01, flag=1 if mine else 0), dt=0.010)
        if not mine:
            rig.send(gun(0.0006), dt=0.001)              # point defence, every frame
        elif i % 3 == 0:
            rig.send(gun(0.125), dt=0.001)               # your gun, every third
        if i == 59:
            end = rig.t
    kicks = rig.engine.fired("shipgun")
    assert not [t for t, _ in kicks if t < start or t > end + 0.03]      # none before, none long after
    assert sum(s for t, s in kicks if t <= end) == pytest.approx(10.0, abs=0.05)


def test_your_first_shot_kicks_even_when_it_arrives_before_its_flag(rig):
    for _ in range(5):
        rig.send(ship_frame(), dt=0.008); rig.send(recoil(0.0, flag=0), dt=0.008)
    rig.send(ship_frame(), dt=0.008)
    rig.send(gun(0.03), dt=0.001)                 # the shot, then the same frame's flag
    rig.send(recoil(0.01, flag=1), dt=0.001)
    assert [s for _, s in rig.engine.fired("shipgun")] == pytest.approx([0.75], abs=0.005)


def test_a_shot_just_after_the_flag_drops_is_still_yours(rig):
    rig.send(ship_frame()); rig.send(recoil(0.01, flag=1), dt=0.001)
    rig.send(recoil(0.005, flag=0), dt=0.016); rig.send(gun(0.03), dt=0.004)
    assert len(rig.engine.fired("shipgun")) == 1
