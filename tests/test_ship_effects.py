import math

import numpy as np
import pytest

from rig import hit, impact, replay, ship_frame, turret


def test_all_zero_freeze_is_not_quantum(rig):
    for _ in range(40):
        rig.send(ship_frame(orientation=(0.0, 0.0, 0.0), power=1))
    assert rig.engine.fired("quantum") == []
    assert rig.engine.level_at("quantum_hum", rig.t) == 0.0


def test_freeze_after_flying_is_quantum(rig):
    for i in range(30):
        rig.send(ship_frame(speed=100.0 + i, demand=20.0))
    for _ in range(30):
        rig.send(ship_frame(speed=0.0, demand=20.0))   # identical frames, speed exactly 0
    assert len(rig.engine.fired("quantum")) == 1
    assert rig.engine.level_at("quantum_hum", rig.t) == 1.0


def test_sitting_down_mid_jump_still_hums(rig):
    rig.wait(2.0)                                     # longer than SEAT_GAP: a new seat
    for _ in range(30):
        rig.send(ship_frame(speed=0.0, demand=20.0))
    assert len(rig.engine.fired("quantum")) == 1


@pytest.mark.parametrize("name", ["hum_spawn", "a_spawn", "missile_spawn"])
def test_spawn_clips_play_no_quantum(name, monkeypatch):
    e = replay(name, monkeypatch).engine
    assert e.fired("quantum") == [] and not any(l for _, l in e.levels.get("quantum_hum", []))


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


def test_event8_during_a_long_push_is_an_explosion(rig):
    # Pushed hard for 20 frames: braking or a jump point, not a collision.
    for _ in range(10):
        rig.send(ship_frame(speed=50.0))
    for _ in range(20):
        rig.send(ship_frame(actual=600.0, speed=50.0))
    rig.send(impact(intensity=0.8), dt=0.005)
    rig.send(ship_frame(actual=600.0, speed=50.0))
    rig.send(ship_frame(speed=50.0))
    assert [s for _, s in rig.engine.fired("explosion")] == pytest.approx([0.8])
    assert rig.engine.fired("impact") == []


@pytest.mark.parametrize("ending", ["grows long", "quantum frame", "new seat"])
def test_event8_in_a_spike_that_is_no_collision_is_an_explosion(rig, ending):
    """An event 8 taken in by a spike still plays if the spike turns out not to
    be a collision: it goes on past SPIKE_FRAMES, ends on the quantum drive's
    all-zero frame, or is dropped because the next frame is from a new seat."""
    for _ in range(10):
        rig.send(ship_frame(speed=50.0))
    rig.send(ship_frame(actual=600.0, speed=50.0))
    rig.send(impact(intensity=0.8), dt=0.005)        # taken in by the spike ...
    if ending == "grows long":
        for _ in range(5):                            # ... which goes on
            rig.send(ship_frame(actual=600.0, speed=50.0))
        rig.send(ship_frame(speed=50.0))
    elif ending == "quantum frame":
        rig.send(ship_frame(speed=0.0))               # ... or ends in exact zeros
    else:
        rig.wait(2.0)                                 # ... or nothing comes for a while
        rig.send(ship_frame(speed=50.0))
    assert [s for _, s in rig.engine.fired("explosion")] == pytest.approx([0.8])
    assert rig.engine.fired("impact") == []


def test_missile_hit_plays_full_strength(monkeypatch):
    e = replay("missile_hit", monkeypatch).engine
    assert max(s for _, s in e.fired("explosion")) == pytest.approx(1.0)
    assert e.fired("impact") == []


def test_b_clusters(monkeypatch):
    assert [s for _, s in replay("b_boom1", monkeypatch).engine.fired("explosion")] == [1.0]
    two = [s for _, s in replay("b_boom2", monkeypatch).engine.fired("explosion")]
    assert two == pytest.approx([0.408, 0.166], abs=0.002)


def test_hit_strength(rig):
    rig.send(hit(shield=0.05)); rig.send(hit(shield=0.0005), dt=0.2)
    assert [s for _, s in rig.engine.fired("hit_taken")] == pytest.approx([1.0, 0.25])


def test_fast_hits_are_thinned(rig):
    for _ in range(8):                      # every 0.03 s: plays the 1st, 4th and 7th
        rig.send(hit(shield=0.01), dt=0.03)
    times = [t for t, _ in rig.engine.fired("hit_taken")]
    assert len(times) == 3 and all(b - a >= 0.07 - 1e-9 for a, b in zip(times, times[1:]))


def test_b_hits_burst(monkeypatch):
    # 22 hits in about 2 s, many arriving in pairs closer than 0.07 s: 11 thuds.
    fired = replay("b_hits", monkeypatch).engine.fired("hit_taken")
    assert 10 <= len(fired) <= 12
    assert all(0.25 <= s <= 1.0 for _, s in fired)


def _ramp(rig, a, b, seconds=3.2):
    n = int(seconds * 60)
    for i in range(1, n + 1):
        rig.send(ship_frame(vtol=a + (b - a) * i / n))


def test_vtol_whirs_then_clunks(rig):
    rig.send(ship_frame(vtol=0.0))
    _ramp(rig, 0.0, 1.0)
    assert len(rig.engine.fired("vtol")) == 1
    assert rig.engine.level_at("vtol", rig.t - 1.0) == 1.0
    rig.send(ship_frame(vtol=1.0))
    assert rig.engine.level_at("vtol", rig.t) == 0.0


def test_vtol_parked_half_way_goes_quiet(rig):
    rig.send(ship_frame(vtol=0.0)); _ramp(rig, 0.0, 0.5, 1.6)
    for _ in range(60):
        rig.send(ship_frame(vtol=0.5))
    assert rig.engine.level_at("vtol", rig.t) == 0.0 and rig.engine.fired("vtol") == []


def test_vtol_whir_is_capped(rig):
    rig.send(ship_frame(vtol=0.0))
    for i in range(13 * 60):                 # a value that never settles, for 13 s
        rig.send(ship_frame(vtol=0.5 + 0.2 * math.sin(i / 10)))
    assert rig.engine.level_at("vtol", rig.t) == 0.0


def test_new_seat_does_not_clunk(rig):
    rig.send(ship_frame(vtol=0.4)); rig.wait(2.0)
    rig.send(ship_frame(vtol=1.0))
    assert rig.engine.fired("vtol") == []


def test_vtol_first_seen_half_way_does_not_whir(rig):
    rig.send(ship_frame(vtol=0.0)); rig.wait(2.0)    # then a new seat
    for _ in range(30):
        rig.send(ship_frame(vtol=0.5))
    assert all(level == 0.0 for _, level in rig.engine.levels["vtol"][1:])


def test_vtol_first_seen_half_way_whirs_once_it_moves(rig):
    rig.send(ship_frame(vtol=0.5))
    _ramp(rig, 0.5, 1.0, 1.6)
    assert rig.engine.level_at("vtol", rig.t - 0.5) == 1.0
    assert len(rig.engine.fired("vtol")) == 1


def test_f_vtol_clip(monkeypatch):
    e = replay("f_vtol", monkeypatch).engine
    assert len(e.fired("vtol")) == 4
    for t in (2.5, 8.0, 14.0, 18.5):            # clip time; all inside a travel
        assert e.level_at("vtol", t) == 1.0
    for t in (5.5, 11.5, 20.8):
        assert e.level_at("vtol", t) == 0.0


@pytest.mark.parametrize("rate, level", [(1.4, 1.0), (0.45, 0.2963), (0.002, 0.0)])
def test_turret_level(rig, rate, level):
    rig.send(turret(rate))
    assert rig.engine.level_at("turret", rig.t) == pytest.approx(level, abs=1e-3)


def test_turret_clips(monkeypatch):
    slow = [l for _, l in replay("g_turn", monkeypatch).engine.levels["turret"]]
    assert 0.25 < float(np.median(slow)) < 0.35
    assert max(l for _, l in replay("g_fast", monkeypatch).engine.levels["turret"]) > 0.95
    assert max(l for _, l in replay("g_seat", monkeypatch).engine.levels["turret"]) < 0.01
    assert "turret" not in replay("d_walk", monkeypatch).engine.levels



def test_sustained_turn_is_full_g(rig):
    for _ in range(90):                     # 1.5 s: five time constants
        rig.send(ship_frame(demand=200.0, actual=200.0, speed=150.0))
    assert rig.engine.level_at("gforce", rig.t) > 0.95


@pytest.mark.parametrize("accel, level", [(20.0, 0.0), (30.0, 0.0), (115.0, 0.25), (200.0, 1.0), (400.0, 1.0)])
def test_gforce_builds_with_the_g(rig, accel, level):
    for _ in range(90):                     # five time constants: settled
        rig.send(ship_frame(demand=accel, actual=accel, speed=150.0))
    assert rig.engine.level_at("gforce", rig.t) == pytest.approx(level, abs=0.02)


def test_crash_frame_does_not_throw_g(rig):
    for i in range(30):
        rig.send(ship_frame(speed=100.0 + i))
    rig.send(ship_frame(actual=37000.0, speed=130.0))
    for i in range(30):
        rig.send(ship_frame(speed=130.0 - i))
    assert max(l for _, l in rig.engine.levels["gforce"]) < 0.05


def test_long_push_is_clamped_not_stuck(rig):
    for _ in range(120):
        rig.send(ship_frame(actual=5000.0, demand=5000.0, speed=200.0))
    assert rig.engine.level_at("gforce", rig.t) == 1.0
    for _ in range(120):
        rig.send(ship_frame(speed=200.0))
    assert rig.engine.level_at("gforce", rig.t) < 0.05


def test_one_nan_frame_does_not_lock_g(rig):
    for _ in range(90):
        rig.send(ship_frame(demand=100.0, actual=100.0, speed=150.0))
    normal = rig.engine.level_at("gforce", rig.t)
    assert 0.1 < normal < 0.25              # squared curve: (100 - 30) / 170 = 0.41, squared 0.17
    rig.send(ship_frame(demand=100.0, actual=float("nan"), speed=150.0))
    for _ in range(3):
        rig.send(ship_frame(demand=100.0, actual=100.0, speed=150.0))
    assert rig.engine.level_at("gforce", rig.t) == pytest.approx(normal, abs=0.01)


def test_idle_follows_power(rig):
    rig.send(ship_frame(power=1)); assert rig.engine.level_at("idle", rig.t) == 1.0
    rig.send(ship_frame(power=0)); assert rig.engine.level_at("idle", rig.t) == 0.0


def test_gforce_and_idle_clips(monkeypatch):
    assert max(l for _, l in replay("a_turn", monkeypatch).engine.levels["gforce"]) > 0.9
    spawn = replay("a_spawn", monkeypatch).engine
    assert spawn.level_at("idle", 3.9) == 1.0 and spawn.level_at("gforce", 3.9) == 0.0
