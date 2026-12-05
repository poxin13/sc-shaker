import pytest

from rig import actor, ship_frame, replay


def expected(v):
    return 0.25 + 0.75 * min(1.0, (v - 1.5) / 10.5)


@pytest.mark.parametrize("vz, plays", [(-0.9, False), (-1.6, True), (-12.0, True)])
def test_landing_threshold_and_size(rig, vz, plays):
    rig.send(actor(off_ground=1, vz=vz))
    rig.send(actor(off_ground=0, vz=vz))
    fired = rig.engine.fired("landing")
    assert (len(fired) == 1) == plays
    if plays:
        assert fired[0][1] == pytest.approx(expected(-vz), abs=1e-6)


def test_eva_then_seat_then_stand_does_not_land(rig):
    rig.send(actor(off_ground=1, vz=-5.0, mode=2, zero_g=1))
    for _ in range(10):
        rig.send(ship_frame())
        rig.send(actor(off_ground=0, vz=0.0))
    rig.wait(2.0)
    rig.send(actor(off_ground=0))
    assert rig.engine.fired("landing") == []


@pytest.mark.parametrize("name, speeds", [
    ("d_jumps", [3.28, 3.27, 3.30]), ("d_drop", [7.49]), ("d_walk", []),
    ("j_ship_jump", [8.47]), ("j_eva_land", [11.77]),
    ("c_ladder", [2.12, 2.04, 1.77, 7.49]),
])
def test_landing_clips(name, speeds, monkeypatch):
    got = [s for _, s in replay(name, monkeypatch).engine.fired("landing")]
    assert got == pytest.approx([expected(v) for v in speeds], abs=0.01)


def test_eva_level(rig):
    rig.send(actor(mode=2, push=3.5, off_ground=1, zero_g=1))
    assert rig.engine.level_at("eva", rig.t) == pytest.approx((3.0 / 11.5) ** 0.6, abs=1e-3)
    rig.send(actor(mode=0, push=5.0))
    assert rig.engine.level_at("eva", rig.t) == 0.0


def test_c_eva_clip(monkeypatch):
    e = replay("c_eva", monkeypatch).engine     # clip t = recording t - 24.8
    assert e.level_at("eva", 2.2) == pytest.approx(0.45, abs=0.05)   # thrusting
    assert e.level_at("eva", 5.2) == 0.0                              # coasting
    assert e.level_at("eva", 7.0) > 0.8                               # braking
