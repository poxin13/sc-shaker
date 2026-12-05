import pytest

from rig import hit, impact, replay, ship_frame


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


def test_explosion_sized_by_intensity(rig):
    rig.send(impact(intensity=1.0, vector=2.0))
    assert [s for _, s in rig.engine.fired("explosion")] == [1.0]
    assert rig.engine.fired("impact") == []


def test_explosion_floor_and_fallback(rig):
    rig.send(impact(intensity=0.1)); rig.wait(1.0)
    rig.send(impact(intensity=None, vector=5.0))
    assert [s for _, s in rig.engine.fired("explosion")] == pytest.approx([0.3, 0.5])


def test_cluster_plays_one_boom(rig):
    for x in (1.0, 1.0, 0.6):
        rig.send(impact(intensity=x), dt=0.09)
    assert [s for _, s in rig.engine.fired("explosion")] == [1.0]


def test_stronger_event_tops_up(rig):
    rig.send(impact(intensity=0.4)); rig.send(impact(intensity=0.6), dt=0.1)
    assert [s for _, s in rig.engine.fired("explosion")] == pytest.approx([0.4, 0.2])


def test_event8_with_a_collision_belongs_to_it(rig):
    # Moving, so the frame after the spike is not mistaken for the quantum
    # drive's all-zero frame. actual=600 alone would play at about 0.65.
    for _ in range(10):
        rig.send(ship_frame(speed=50.0))
    rig.send(ship_frame(actual=600.0, speed=50.0))   # one-frame collision spike
    rig.send(impact(intensity=1.0), dt=0.005)        # arrives while the spike is under way
    rig.send(ship_frame(speed=50.0))                  # spike over: impact plays
    rig.send(impact(intensity=1.0), dt=0.1)          # within CRASH_LINK of it
    assert rig.engine.fired("explosion") == []
    assert rig.engine.fired("impact")[0][1] == pytest.approx(1.0)   # raised by the event
    assert sum(s for _, s in rig.engine.fired("impact")) == pytest.approx(1.0)


def test_missile_hit_plays_full_strength(monkeypatch):
    e = replay("missile_hit", monkeypatch).engine
    assert max(s for _, s in e.fired("explosion")) == pytest.approx(1.0)
    assert e.fired("impact") == []


def test_b_clusters(monkeypatch):
    assert [s for _, s in replay("b_boom1", monkeypatch).engine.fired("explosion")] == [1.0]
    two = [s for _, s in replay("b_boom2", monkeypatch).engine.fired("explosion")]
    assert two == pytest.approx([0.408, 0.166], abs=0.002)


def test_hit_strength(rig):
    rig.send(hit(15.0)); rig.send(hit(3.0), dt=0.2)
    assert [s for _, s in rig.engine.fired("hit")] == pytest.approx([1.0, 0.25])


def test_fast_hits_are_thinned(rig):
    for _ in range(8):                      # every 0.03 s: plays the 1st, 4th and 7th
        rig.send(hit(10.0), dt=0.03)
    times = [t for t, _ in rig.engine.fired("hit")]
    assert len(times) == 3 and all(b - a >= 0.07 - 1e-9 for a, b in zip(times, times[1:]))


def test_b_hits_burst(monkeypatch):
    # 22 hits in about 2 s, many arriving in pairs closer than 0.07 s: 11 thuds.
    fired = replay("b_hits", monkeypatch).engine.fired("hit")
    assert 10 <= len(fired) <= 12
    assert all(0.25 <= s <= 1.0 for _, s in fired)
