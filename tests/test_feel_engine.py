"""The A/B feel switches in the engine: bigger hits feel deeper, steady maneuvering."""
from __future__ import annotations

import numpy as np
import pytest

from shaker import engine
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
    s = owner_settings(); s["feel_b"] = {"size_pitch": True}
    e = engine.Engine(s, SR)
    shift = s["centre"] / engine.NOMINAL_CENTRE
    band = lambda f: min(max(f * shift, s["band_low"]), s["band_high"])
    assert _first_voice(e, "impact", strength).f0 == pytest.approx(band(58.0 * scale))


def test_size_pitch_off_is_unchanged(clock):
    s = owner_settings(); e = engine.Engine(s, SR)
    shift = s["centre"] / engine.NOMINAL_CENTRE
    assert _first_voice(e, "impact", 0.3).f0 == pytest.approx(min(max(58.0 * shift, s["band_low"]), s["band_high"]))


def test_steady_maneuver_has_no_flutter(clock):
    s = owner_settings(); s["feel_b"] = {"steady_maneuver": True}
    x = run(clock, engine.Engine(s, SR), {"maneuver": 0.8}, 3.0)[SR:]
    assert swing(envelope(x)) < 0.10


def test_flipping_steady_maneuver_mid_play_does_not_click(clock):
    s = owner_settings(); e = engine.Engine(s, SR)
    a = run(clock, e, {"maneuver": 0.8}, 1.0)
    s["feel_b"] = {"steady_maneuver": True}
    b = run(clock, e, {"maneuver": 0.8}, 1.0)
    assert np.max(np.abs(np.diff(np.concatenate([a, b])))) < 0.05


def test_steady_maneuver_is_as_loud_as_the_flutter(clock):
    def rms(feel):
        s = owner_settings(); s["feel_b"] = feel
        x = run(clock, engine.Engine(s, SR), {"maneuver": 0.8}, 3.0)[SR:]
        return float(np.sqrt(np.mean(x ** 2)))
    assert rms({"steady_maneuver": True}) == pytest.approx(rms({}), rel=0.10)


def test_g_drop_lowers_the_tone(clock):
    def bed(on):
        s = owner_settings(); s["feel_b"] = {"g_drop": on}
        s["band_low"] = 15.0           # room below, or both clamp at the band edge
        e = engine.Engine(s, SR); run(clock, e, {"thrust": 0.5, "gforce": 1.0}, 1.0)
        return e._bed.freq, s["band_low"]
    a, _ = bed(False); b, low = bed(True)
    print("g_drop bed Hz: off", a, "on", b)
    assert b < a - 2.0 and b >= low


def test_rough_thrust_wanders_inside_the_band(clock):
    s = owner_settings(); s["feel_b"] = {"rough_thrust": True}
    e = engine.Engine(s, SR); freqs = []
    for _ in range(300):
        run(clock, e, {"thrust": 1.0}, N / SR); freqs.append(e._bed.freq)
    f = np.array(freqs[50:])
    print("rough std/min/max", f.std(), f.min(), f.max())
    assert f.std() > 0.3 and f.min() >= s["band_low"] and f.max() <= s["band_high"]


def test_rough_thrust_off_is_steady(clock):
    e = engine.Engine(owner_settings(), SR); freqs = []
    for _ in range(300):
        run(clock, e, {"thrust": 1.0}, N / SR); freqs.append(e._bed.freq)
    assert np.std(freqs[50:]) < 0.01


def test_rough_thrust_flip_no_click(clock):
    s = owner_settings(); e = engine.Engine(s, SR)
    a = run(clock, e, {"thrust": 1.0}, 1.0); s["feel_b"] = {"rough_thrust": True}
    b = run(clock, e, {"thrust": 1.0}, 1.0); s["feel_b"] = {}
    c = run(clock, e, {"thrust": 1.0}, 1.0)
    assert np.max(np.abs(np.diff(np.concatenate([a, b, c])))) < 0.05


def test_nothing_above_the_band_with_rough_thrust(clock):
    s = owner_settings(); s["feel_b"] = {"rough_thrust": True}
    x = run(clock, engine.Engine(s, SR), {"thrust": 1.0}, 3.0)[SR:]
    spec = np.abs(np.fft.rfft(x)) ** 2
    freqs = np.fft.rfftfreq(len(x), 1.0 / SR)
    assert spec[freqs > s["band_high"] + 1.0].sum() < 0.005 * spec.sum()


def test_feel_b_that_is_not_a_dict_means_off(clock):
    s = owner_settings(); s["feel_b"] = None
    assert engine.Engine(s, SR)._b("g_drop") is False
