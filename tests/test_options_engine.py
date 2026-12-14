"""The engine's options: bigger hits feel deeper, steady turning, ducking, the hum cap."""
from __future__ import annotations

import copy

import numpy as np
import pytest

from shaker import engine
from shaker.settings import DEFAULTS
from test_engine_levels import SR, N, owner_settings, run, envelope, swing


@pytest.fixture
def clock(monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(engine.time, "monotonic", lambda: now[0])
    return now


def _first_voice(e, effect, strength):
    e.trigger(effect, strength); e.render(N)
    return [v for v in e._voices if v.effect == effect][0]


@pytest.mark.parametrize("strength, scale", [(1.0, 0.85), (0.3, 1.06)])
def test_size_pitch(clock, strength, scale):
    s = owner_settings()
    e = engine.Engine(s, SR)
    shift = s["centre"] / engine.NOMINAL_CENTRE
    band = lambda f: min(max(f * shift, s["band_low"]), s["band_high"])
    assert _first_voice(e, "impact", strength).f0 == pytest.approx(band(58.0 * scale))


def test_a_top_up_is_pitched_by_the_total(clock):
    # An explosion that grows: 0.408, then a top-up of 0.166 to 0.574.
    s = owner_settings()
    e = engine.Engine(s, SR)
    shift = s["centre"] / engine.NOMINAL_CENTRE
    band = lambda f: min(max(f * shift, s["band_low"]), s["band_high"])
    e.trigger("explosion", 0.166, pitch=0.574); e.render(N)
    v = [v for v in e._voices if v.effect == "explosion"][0]
    assert v.f0 == pytest.approx(band(50.0 * (1.15 - 0.30 * 0.574)))
    assert v.amp == pytest.approx(0.166)


def test_size_pitch_off_is_unchanged(clock):
    s = owner_settings(); s["size_pitch"] = False; e = engine.Engine(s, SR)
    shift = s["centre"] / engine.NOMINAL_CENTRE
    assert _first_voice(e, "impact", 0.3).f0 == pytest.approx(min(max(58.0 * shift, s["band_low"]), s["band_high"]))


def test_turning_is_steady_by_default(clock):
    def swell(**options):
        s = owner_settings(); s.update(options)
        x = run(clock, engine.Engine(s, SR), {"maneuver": 0.6}, 3.0)[SR:]
        return swing(envelope(x))
    assert swell() < 0.05
    assert swell(steady_maneuver=False) > 0.2


def test_flipping_steady_maneuver_mid_play_does_not_click(clock):
    s = owner_settings(); s["steady_maneuver"] = False; e = engine.Engine(s, SR)
    a = run(clock, e, {"maneuver": 0.8}, 1.0)
    s["steady_maneuver"] = True
    b = run(clock, e, {"maneuver": 0.8}, 1.0)
    assert np.max(np.abs(np.diff(np.concatenate([a, b])))) < 0.05


def test_steady_maneuver_is_as_loud_as_the_flutter(clock):
    def rms(steady):
        s = owner_settings(); s["steady_maneuver"] = steady
        x = run(clock, engine.Engine(s, SR), {"maneuver": 0.8}, 3.0)[SR:]
        return float(np.sqrt(np.mean(x ** 2)))
    assert rms(True) == pytest.approx(rms(False), rel=0.10)


def test_g_drop_lowers_the_tone(clock):
    def bed(on):
        s = owner_settings(); s["g_drop"] = on
        s["band_low"] = 15.0           # room below, or both clamp at the band edge
        e = engine.Engine(s, SR); run(clock, e, {"thrust": 0.5, "gforce": 1.0}, 1.0)
        return e._bed.freq, s["band_low"]
    a, _ = bed(False); b, low = bed(True)
    assert b < a - 2.0 and b >= low


def test_rough_thrust_wanders_inside_the_band(clock):
    s = owner_settings()
    e = engine.Engine(s, SR); freqs = []
    for _ in range(300):
        run(clock, e, {"thrust": 1.0}, N / SR); freqs.append(e._bed.freq)
    f = np.array(freqs[50:])
    assert f.std() > 0.3 and f.min() >= s["band_low"] and f.max() <= s["band_high"]


def test_rough_thrust_off_is_steady(clock):
    s = owner_settings(); s["rough_thrust"] = False
    e = engine.Engine(s, SR); freqs = []
    for _ in range(300):
        run(clock, e, {"thrust": 1.0}, N / SR); freqs.append(e._bed.freq)
    assert np.std(freqs[50:]) < 0.01


def test_rough_thrust_flip_no_click(clock):
    s = owner_settings(); s["rough_thrust"] = False; e = engine.Engine(s, SR)
    a = run(clock, e, {"thrust": 1.0}, 1.0); s["rough_thrust"] = True
    b = run(clock, e, {"thrust": 1.0}, 1.0); s["rough_thrust"] = False
    c = run(clock, e, {"thrust": 1.0}, 1.0)
    assert np.max(np.abs(np.diff(np.concatenate([a, b, c])))) < 0.05


def test_nothing_above_the_band_with_rough_thrust(clock):
    s = owner_settings()
    x = run(clock, engine.Engine(s, SR), {"thrust": 1.0}, 3.0)[SR:]
    spec = np.abs(np.fft.rfft(x)) ** 2
    freqs = np.fft.rfftfreq(len(x), 1.0 / SR)
    assert spec[freqs > s["band_high"] + 1.0].sum() < 0.005 * spec.sum()


def test_rough_thrust_stays_inside_a_tight_band(clock):
    s = owner_settings(); s["band_high"] = 34.0
    e = engine.Engine(s, SR); freqs = []; xs = []
    for _ in range(300):
        xs.append(run(clock, e, {"thrust": 1.0}, N / SR)); freqs.append(e._bed.freq)
    assert max(freqs) <= s["band_high"]
    x = np.concatenate(xs)[SR:]
    # Hann-windowed (a bare FFT leaks from a tone this close to the edge). The
    # wander's own skirt still puts ~0.8% within 1 Hz above the edge, so look
    # from 2 Hz up, where the measured share is ~0.2%.
    spec = np.abs(np.fft.rfft(x * np.hanning(len(x)))) ** 2
    f = np.fft.rfftfreq(len(x), 1.0 / SR)
    assert spec[f > s["band_high"] + 2.0].sum() < 0.005 * spec.sum()


def test_rough_thrust_is_exactly_off_again_after_a_flip(clock):
    s = owner_settings(); e = engine.Engine(s, SR)
    run(clock, e, {"thrust": 1.0}, 1.0)
    s["rough_thrust"] = False
    run(clock, e, {"thrust": 1.0}, 3.0)
    assert e._rough == 0.0


def test_an_option_missing_from_the_settings_takes_its_default(clock):
    s = owner_settings(); del s["g_drop"]; del s["cut_through"]
    e = engine.Engine(s, SR)
    assert e._opt("g_drop") is True and e._opt("cut_through") is False


def test_there_is_no_rumble_level():
    assert "rumble" not in engine.LEVELS and "rumble" not in engine.hums("ship")


def _ducks(clock, s, schedule, seconds, levels={"thrust": 1.0}):
    """Run, triggering (t, effect, strength) from `schedule`; return e._duck per block."""
    e = engine.Engine(s, SR); out, t, i = [], 0.0, 0
    sched = sorted(schedule)
    while t < seconds:
        while i < len(sched) and sched[i][0] <= t:
            e.trigger(sched[i][1], sched[i][2]); i += 1
        run(clock, e, levels, N / SR); out.append(e._duck); t += N / SR
    return np.array(out)


@pytest.mark.parametrize("gun", ["shipgun", "weapon"])
def test_own_guns_leave_the_hums_alone_at_zero(clock, gun):
    s = owner_settings()
    s["gun_ducking"] = 0.0
    d = _ducks(clock, s, [(0.5 + 0.1 * k, gun, 0.75) for k in range(20)], 3.0)
    assert d.min() > 0.99


def test_gun_ducking_sets_how_far_guns_dip(clock):
    # Its own slider: the hits' Ducking slider plays no part in it.
    sched = [(0.5 + 0.1 * k, "shipgun", 0.75) for k in range(20)]
    seg = slice(int(0.7 * SR / N), int(2.4 * SR / N))
    dips = []
    for g in (0.2, 0.6):
        s = owner_settings()
        s["gun_ducking"], s["ducking"] = g, 0.0
        burst = _ducks(clock, s, sched, 3.0)[seg]
        assert np.percentile(burst, 95) - np.percentile(burst, 5) < 0.05    # steady
        dips.append(1 - burst.mean())
    assert dips[0] > 0.02 and dips[1] == pytest.approx(3 * dips[0], rel=0.05)


def test_a_hit_under_gunfire_still_dips_by_ducking(clock):
    s = owner_settings()
    s["gun_ducking"], s["ducking"] = 0.0, 0.65
    sched = [(0.5 + 0.1 * k, "shipgun", 0.75) for k in range(20)] + [(1.2, "hit_taken", 1.0)]
    d = _ducks(clock, s, sched, 3.0)
    assert d[int(1.1 * SR / N)] > 0.99 and d[int(1.25 * SR / N)] < 0.6


def test_hit_burst_does_not_pump(clock):
    sched = [(0.5 + 0.25 * k, "hit_taken", 1.0) for k in range(8)]
    d = _ducks(clock, owner_settings(), sched, 3.0)
    seg = slice(int(0.8 * SR / N), int(2.2 * SR / N))
    assert np.ptp(d[seg]) < 0.05


def test_hums_return_after_the_last_hit(clock):
    s = owner_settings()
    d = _ducks(clock, s, [(0.5, "hit_taken", 1.0)], 2.0)
    assert d[int(1.2 * SR / N)] > 0.98                  # isolated: short hold


def test_hums_return_after_a_burst(clock):
    s = owner_settings()
    d = _ducks(clock, s, [(0.5 + 0.25 * k, "hit_taken", 1.0) for k in range(8)], 4.0)
    assert d[int(3.5 * SR / N)] > 0.98                  # last hit at 2.25 s


def test_a_boom_holds_the_dip_while_it_rings(clock):
    s = owner_settings()
    d = _ducks(clock, s, [(0.5, "explosion", 1.0)], 2.0)
    assert (d[int(0.55 * SR / N):int(0.9 * SR / N)] < 0.9).all()


def test_guns_step_back_under_incoming_hits(clock):
    def gun_amp(sched):
        s = owner_settings(); s["cut_through"] = True
        e = engine.Engine(s, SR)
        for t, eff, st in sched:
            e.trigger(eff, st)
        e.render(N)
        return max(v.amp for v in e._voices if v.effect == "shipgun")
    alone = gun_amp([(0, "shipgun", 0.75)])
    under = gun_amp([(0, "hit_taken", 1.0), (0, "shipgun", 0.75)])
    assert under == pytest.approx(0.3 * alone)


def test_gun_fire_after_a_hit_settles_at_the_light_dip(clock):
    s = owner_settings()
    sched = [(0.5, "hit_taken", 1.0)] + [(0.6 + 0.1 * k, "shipgun", 0.75) for k in range(20)]
    d = _ducks(clock, s, sched, 3.0)
    gun = _ducks(clock, s, [(0.5 + 0.1 * k, "shipgun", 0.75) for k in range(25)], 3.0)
    light = gun[int(1.0 * SR / N):int(2.4 * SR / N)].min()      # the gun-only dip
    after = d[int(2.0 * SR / N):int(2.5 * SR / N)]
    assert abs(after.mean() - light) < 0.03


def test_a_switched_off_thud_does_not_cut_guns_or_count(clock):
    s = owner_settings(); s["cut_through"] = True
    s["effects"]["hit_taken"]["on"] = False
    e = engine.Engine(s, SR)
    e.trigger("hit_taken", 1.0); e.trigger("shipgun", 0.75)
    e.render(N)
    assert e._important_until == 0.0
    assert max(v.amp for v in e._voices if v.effect == "shipgun") == pytest.approx(0.75)


FOUR = {"gforce": 0.8, "maneuver": 0.8, "thrust": 0.8, "speed": 0.8}
# The order of the ship hums when the numbers in the place tests below were worked out.
PLACES = [k for k in DEFAULTS["order"]["ship"] if k not in ("boost", "atmosphere", "hit_rumble")]


def _capped(clock, levels, order=None, cap=3, seconds=1.0):
    s = owner_settings(); s["hum_cap"] = cap
    if order: s["order"] = {"ship": order}
    e = engine.Engine(s, SR)
    run(clock, e, levels, seconds)
    return e


def test_speed_steps_aside_by_default(clock):
    e = _capped(clock, FOUR)
    assert e._cap_gain["speed"] < 0.05
    assert all(e._cap_gain[k] > 0.95 for k in ("gforce", "maneuver", "thrust"))


def test_your_order_decides(clock):
    e = _capped(clock, FOUR, order=["speed", "thrust", "maneuver", "gforce"])
    assert e._cap_gain["gforce"] < 0.05 and e._cap_gain["speed"] > 0.95


def test_a_strong_low_hum_beats_a_faint_high_one(clock):
    e = _capped(clock, {"gforce": 0.8, "maneuver": 0.15, "thrust": 0.8, "speed": 1.0}, order=PLACES)
    assert e._cap_gain["maneuver"] < 0.05 and e._cap_gain["speed"] > 0.95


def test_hum_cap_zero_is_off(clock):
    five = {"gforce": 0.6, "maneuver": 0.6, "thrust": 0.6, "speed": 0.6, "idle": 0.6}
    s = owner_settings(); s["hum_cap"] = 0
    e = engine.Engine(s, SR)
    run(clock, e, five, 1.0)
    assert all(g == 1.0 for g in e._cap_gain.values())
    s["hum_cap"] = 2
    run(clock, e, five, 1.0)
    assert sum(g > 0.95 for k, g in e._cap_gain.items() if k in five) == 2


def test_cap_setting(clock):
    e = _capped(clock, FOUR, cap=2)
    assert sum(e._cap_gain[k] > 0.95 for k in FOUR) == 2


def test_a_silenced_hum_glides(clock):
    s = owner_settings(); s["hum_cap"] = 3
    e = engine.Engine(s, SR)
    a = run(clock, e, {"gforce": 0.8, "maneuver": 0.8, "thrust": 0.8}, 0.5)
    b = run(clock, e, FOUR, 0.02)
    assert e._cap_gain["speed"] > 0.9            # not yet gone after 20 ms
    c = run(clock, e, FOUR, 0.5)
    assert e._cap_gain["speed"] < 0.05
    assert np.max(np.abs(np.diff(np.concatenate([a, b, c])))) < 0.05


def test_the_margin_holds_a_place(clock):
    s = owner_settings(); s["hum_cap"] = 3; s["order"] = {"ship": PLACES}
    e = engine.Engine(s, SR)
    run(clock, e, {"gforce": 0.8, "maneuver": 0.15, "thrust": 0.8, "speed": 1.0}, 1.0)
    run(clock, e, {"gforce": 0.8, "maneuver": 0.2, "thrust": 0.8, "speed": 1.0}, 1.0)
    assert e._cap_gain["maneuver"] < 0.05       # 0.2 x 0.5625 < 0.100 x 1.5
    run(clock, e, {"gforce": 0.8, "maneuver": 0.3, "thrust": 0.8, "speed": 1.0}, 1.0)
    assert e._cap_gain["maneuver"] > 0.95


def test_each_section_keeps_its_own_hums(clock):
    e = _capped(clock, dict(FOUR, eva=0.8))
    assert e._cap_gain["eva"] == 1.0
    assert sum(e._cap_gain[k] < 0.05 for k in FOUR) == 1


def test_a_hum_under_test_always_plays(clock):
    s = owner_settings(); s["hum_cap"] = 3
    e = engine.Engine(s, SR)
    e.test("speed")
    run(clock, e, FOUR, 1.0)
    assert e._cap_gain["speed"] == 1.0


def _new_hums(monkeypatch, group, names=("rover", "rover_tyres")):
    """Two new level effects in `group`, with no DEFAULT_ORDER entry."""
    for k in names:
        monkeypatch.setitem(engine.EFFECTS, k, {"kind": "level", "gain": 0.3, "group": group,
                                                "label": k})
        monkeypatch.setitem(engine.LEVEL_PITCH, k, (30.0, 6.0))
    monkeypatch.setattr(engine, "LEVELS", engine.LEVELS + names)
    s = owner_settings(); s["hum_cap"] = 1
    for k in names:
        s["effects"][k] = {"gain": 0.5, "on": True}
    return s


@pytest.mark.parametrize("group, kept", [("ship", 1), ("ground", 2)])
def test_a_hum_without_a_default_place_is_capped(clock, monkeypatch, group, kept):
    e = engine.Engine(_new_hums(monkeypatch, group), SR)
    x = run(clock, e, {"thrust": 0.8, "rover": 0.8, "rover_tyres": 0.8}, 1.0)
    assert np.abs(x).max() > 0.05
    assert sum(e._cap_gain[k] > 0.95 for k in ("thrust", "rover", "rover_tyres")) == kept


def test_a_hum_missing_from_the_order_does_not_stop_the_sound(clock, monkeypatch):
    monkeypatch.setattr(engine, "effect_order", lambda s, group: [])
    e = _capped(clock, FOUR)                 # four hums, a cap of 3, and no places at all
    assert sum(e._cap_gain[k] > 0.95 for k in FOUR) == 3


def test_a_switched_off_hum_takes_no_place(clock):
    # Engine idle starts switched off, yet its level is 1.0 whenever the ship
    # is powered.
    s = copy.deepcopy(DEFAULTS); s["hum_cap"] = 3
    s["effects"]["idle"]["on"] = False
    s["effects"]["speed"]["on"] = True
    e = engine.Engine(s, SR)
    run(clock, e, {"thrust": 0.8, "maneuver": 0.8, "speed": 0.58, "idle": 1.0}, 1.0)
    assert e._cap_gain["speed"] > 0.95


def test_a_hum_turned_down_keeps_its_place(clock):
    s = copy.deepcopy(DEFAULTS); s["hum_cap"] = 3
    s["effects"]["idle"].update(on=True, gain=0.01)
    s["effects"]["speed"]["on"] = True
    e = engine.Engine(s, SR)
    run(clock, e, {"thrust": 0.8, "maneuver": 0.8, "speed": 0.58, "idle": 1.0}, 1.0)
    assert e._cap_gain["idle"] > 0.95 and e._cap_gain["speed"] < 0.05   # 0.075 beats 0.058


@pytest.mark.parametrize("how, settled", [("switched off", 50), ("stepped aside", 100)])
def test_rough_thrust_follows_audible_thrust(clock, how, settled):
    s = owner_settings()
    if how == "switched off":
        s["effects"]["thrust"]["on"] = False
    else:                                   # maneuver 0.8 x 0.75^2 beats thrust 1.0 x 0.75^3
        s["hum_cap"] = 1
    e = engine.Engine(s, SR); freqs = []
    for _ in range(200):
        run(clock, e, {"maneuver": 0.8, "thrust": 1.0}, N / SR); freqs.append(e._bed.freq)
    assert np.std(freqs[settled:]) < 0.01


@pytest.mark.parametrize("hum_low, band_low, centre, want", [
    (0.0, 24.0, 29.0, 24.0),
    (27.0, 24.0, 29.0, 27.0),
    (35.0, 24.0, 29.0, 29.0),
    (20.0, 24.0, 29.0, 24.0),
])
def test_hum_floor(hum_low, band_low, centre, want):
    s = {"hum_low": hum_low, "band_low": band_low, "centre": centre}
    assert engine.hum_floor(s) == want


def test_hum_floor_without_the_key_is_band_low():
    assert engine.hum_floor({"band_low": 24.0, "centre": 29.0}) == 24.0


def _hum_settings():
    s = owner_settings()
    s.update(band_low=24.0, centre=29.0, hum_low=27.0)
    return s


def test_steady_hums_keep_to_their_floor_and_thuds_go_lower(clock):
    s = _hum_settings()
    e = engine.Engine(s, SR); freqs = []
    for _ in range(200):
        run(clock, e, {"gforce": 1.0, "thrust": 1.0}, N / SR); freqs.append(e._bed.freq)
    assert min(freqs) >= 27.0 - 1e-6
    boom = _first_voice(engine.Engine(s, SR), "explosion", 1.0)
    assert boom.f1 < 27.0


def test_hum_low_above_the_centre_is_held_at_the_centre(clock):
    s = _hum_settings(); s["hum_low"] = 60.0
    e = engine.Engine(s, SR)
    run(clock, e, {"gforce": 1.0}, 1.0)
    assert e._bed.freq == pytest.approx(29.0)


def test_hum_low_zero_is_bit_identical_to_absent(clock):
    a = owner_settings(); a["hum_low"] = 0.0
    b = owner_settings(); b.pop("hum_low", None)
    xa = run(clock, engine.Engine(a, SR), {"thrust": 1.0, "gforce": 1.0}, 1.0)
    xb = run(clock, engine.Engine(b, SR), {"thrust": 1.0, "gforce": 1.0}, 1.0)
    assert np.array_equal(xa, xb)
