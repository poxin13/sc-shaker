import pytest

from rig import replay, ship_frame


def test_all_zero_freeze_is_not_quantum(rig):
    for _ in range(40):
        rig.send(ship_frame(orientation=(0.0, 0.0, 0.0), power=1))
    assert rig.engine.fired("quantum") == []
    assert rig.engine.level_at("quantum", rig.t) == 0.0

def test_freeze_after_flying_is_quantum(rig):
    for i in range(30):
        rig.send(ship_frame(speed=100.0 + i, demand=20.0))
    for _ in range(30):
        rig.send(ship_frame(speed=0.0, demand=20.0))   # identical frames, speed exactly 0
    assert len(rig.engine.fired("quantum")) == 1
    assert rig.engine.level_at("quantum", rig.t) == 1.0

def test_sitting_down_mid_jump_still_hums(rig):
    rig.wait(2.0)                                     # longer than SEAT_GAP: a new seat
    for _ in range(30):
        rig.send(ship_frame(speed=0.0, demand=20.0))
    assert len(rig.engine.fired("quantum")) == 1

@pytest.mark.parametrize("name", ["hum_spawn", "a_spawn", "missile_spawn"])
def test_spawn_clips_play_no_quantum(name, monkeypatch):
    e = replay(name, monkeypatch).engine
    assert e.fired("quantum") == [] and not any(l for _, l in e.levels.get("quantum", []))
