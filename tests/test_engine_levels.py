"""The continuous effects, generally.

Held at a steady level they should feel steady -- no beating between effects
that play together, no wobble of their own -- except the wormhole surge and the
maneuver flutter, which are meant to swell. Measured roughly the way a shaker
is felt: the loudness envelope (magnitude of the analytic signal, smoothed over
40 ms) and its swing, (p95 - p5) / p95.
"""
from __future__ import annotations

import copy

import numpy as np
import pytest

from shaker import engine
from shaker.settings import DEFAULTS

SR, N = 48000, 480          # sample rate, block size
SECONDS = 3.0               # rendered; the first second (the fade-in) is skipped

# RMS of each effect alone at level 0.8 (owner settings below), measured the
# same way with the engine before the effects shared one tone, so a fader keeps
# meaning about what it meant. Thrust's is one stretch of its old random wobble
# (about 0.18 averaged over 30 s).
OLD_RMS = {
    "thrust": 0.1633,
    "speed": 0.2825,
    "maneuver": 0.1797,
    "quantum_hum": 0.2080,
    # The jump point surges were 0.0414 until 0.4.1 made them about as strong
    # as the other hums, once the gate and the tunnel had a slider each.
    "wormhole": 0.1658,
    "wormhole_tunnel": 0.1658,
}


def owner_settings() -> dict:
    s = copy.deepcopy(DEFAULTS)
    s.update(centre=32.0, band_low=26.0, band_high=65.0, master=1.0, muted=False)
    for e in s["effects"].values():
        e["gain"], e["on"] = 0.5, True
    return s


@pytest.fixture
def clock(monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(engine.time, "monotonic", lambda: now[0])
    return now


def run(clock, e, levels, seconds):
    """Render `seconds` from `e`, refreshing every level in `levels` each block
    the way the telemetry does."""
    out = []
    for _ in range(int(round(seconds * SR / N))):
        clock[0] += N / SR
        for k, level in levels.items():
            e.set_level(k, level)
        out.append(e.render(N))
    return np.concatenate(out)


def play(clock, levels):
    """SECONDS of a fresh engine holding `levels`, without the first second."""
    return run(clock, engine.Engine(owner_settings(), SR), levels, SECONDS)[SR:]


def envelope(x):
    """Magnitude of the analytic signal, smoothed over 40 ms, edges trimmed."""
    h = np.zeros(len(x))
    h[0] = 1.0
    h[1:len(x) // 2] = 2.0
    env = np.abs(np.fft.ifft(np.fft.fft(x) * h))
    width = int(0.04 * SR)
    env = np.convolve(env, np.ones(width) / width, mode="same")
    edge = int(0.05 * SR)
    return env[edge:-edge]


def swing(env):
    p5, p95 = np.percentile(env, [5, 95])
    return (p95 - p5) / p95


def strongest_rate(env):
    """The rate, in Hz, at which the envelope swings most (0.5-25 Hz)."""
    spectrum = np.abs(np.fft.rfft(env - env.mean()))
    f = np.fft.rfftfreq(len(env), 1.0 / SR)
    inside = (f > 0.5) & (f < 25.0)
    return float(f[inside][np.argmax(spectrum[inside])])


@pytest.mark.parametrize("thrust", [1.0, 0.3])
def test_thrust_and_speed_do_not_beat(clock, thrust):
    assert swing(envelope(play(clock, {"thrust": thrust, "speed": 1.0}))) < 0.10


def test_thrust_alone_is_steady(clock):
    assert swing(envelope(play(clock, {"thrust": 1.0}))) < 0.15


def test_speed_alone_is_steady(clock):
    assert swing(envelope(play(clock, {"speed": 1.0}))) < 0.03


def test_quantum_hum_is_steady(clock):
    assert swing(envelope(play(clock, {"quantum_hum": 1.0}))) < 0.10


def test_wormhole_keeps_its_surge(clock):
    env = envelope(play(clock, {"wormhole": 0.8}))
    assert swing(env) > 0.50
    assert 1.3 <= strongest_rate(env) <= 3.5


def test_maneuver_keeps_its_flutter(clock):
    s = owner_settings(); s["steady_maneuver"] = False
    env = envelope(run(clock, engine.Engine(s, SR), {"maneuver": 0.8}, SECONDS)[SR:])
    assert swing(env) > 0.50
    assert 6.0 <= strongest_rate(env) <= 8.0


def test_idle_is_steady(clock):
    assert swing(envelope(play(clock, {"idle": 1.0}))) < 0.03


def test_idle_under_thrust_does_not_beat(clock):
    assert swing(envelope(play(clock, {"thrust": 1.0, "idle": 1.0}))) < 0.10


@pytest.mark.parametrize("effect", sorted(OLD_RMS))
def test_loudness_roughly_unchanged(clock, effect):
    rms = float(np.sqrt(np.mean(play(clock, {effect: 0.8}) ** 2)))
    assert 0.7 * OLD_RMS[effect] <= rms <= 1.3 * OLD_RMS[effect]


@pytest.mark.parametrize("levels", [
    {"thrust": 1.0},
    {"thrust": 1.0, "maneuver": 0.8},
    {"thrust": 0.8},                        # its harmonic just inside the band
    {"wormhole": 0.8, "maneuver": 0.8},
    {"vtol": 1.0},
    {"turret": 1.0},
    {"eva": 1.0},
    {"gforce": 1.0, "idle": 1.0},
], ids=["thrust", "thrust+maneuver", "thrust-0.8", "wormhole+maneuver", "vtol", "turret",
        "eva", "gforce+idle"])
def test_nothing_above_the_band(clock, levels):
    """The page promises that nothing outside the band reaches the shaker."""
    x = play(clock, levels)
    power = np.abs(np.fft.rfft(x * np.hanning(len(x)))) ** 2
    f = np.fft.rfftfreq(len(x), 1.0 / SR)
    above = power[f > owner_settings()["band_high"] + 1.0].sum()
    assert above < 0.005 * power.sum()


@pytest.mark.parametrize("jumping, steady",
                         [((k,), ()) for k in engine.LEVELS]
                         + [(engine.LEVELS, ()), (("thrust",), ("speed",))],
                         ids=list(engine.LEVELS) + ["all", "thrust-over-speed"])
def test_no_click_on_level_jump(clock, jumping, steady):
    """Levels jump 0 -> 1 and 1 -> 0 from one block to the next: held on for
    half a second, then on for a single block. Thrust coming and going over a
    steady speed hum also moves the pitch of the tone they share."""
    e = engine.Engine(owner_settings(), SR)
    out = []
    for block in range(200):
        level = 1.0 if 50 <= block < 100 or block == 150 else 0.0
        levels = {**dict.fromkeys(steady, 1.0), **dict.fromkeys(jumping, level)}
        out.append(run(clock, e, levels, N / SR))
    x = np.concatenate(out)
    assert np.max(np.abs(x)) > 0.05                 # it did play
    assert np.max(np.abs(np.diff(x))) < 0.05


def test_a_level_fades_when_its_telemetry_stops(clock):
    """The turret's events stop when you leave the seat, and nothing sets its
    level back to zero: it fades by itself once it is STALE_AFTER old, while a
    level that is refreshed every block keeps playing."""
    def rms(x):
        return float(np.sqrt(np.mean(x ** 2)))

    kept = run(clock, engine.Engine(owner_settings(), SR), {"turret": 1.0}, 1.5)
    assert rms(kept[-int(0.2 * SR):]) > 0.1

    once = engine.Engine(owner_settings(), SR)
    once.set_level("turret", 1.0)
    x = run(clock, once, {}, 1.5)                   # stale after 0.35 s, then the fade
    assert rms(x[int(0.15 * SR):int(0.3 * SR)]) > 0.1
    assert not x[-int(0.2 * SR):].any()


def test_each_meter_shows_its_own_effect(clock):
    e = engine.Engine(owner_settings(), SR)
    run(clock, e, {"speed": 0.8, "thrust": 0.8}, 1.0)
    assert e.activity["speed"] == pytest.approx(0.8 * 0.5, rel=0.05)   # not the sum
    assert e.activity["thrust"] > 0.1
    assert e.activity["quantum_hum"] == 0.0


@pytest.mark.parametrize("effect", [k for k in engine.LEVELS if k not in engine.HITS])
def test_test_button_plays_a_level_effect(clock, effect):
    """Test holds the effect at 0.8 for 1.5 s, as if the game had asked for it.
    (Effects with a hit sound of their own fire that too, so they are left out.)"""
    def rms(x):
        return float(np.sqrt(np.mean(x ** 2)))

    held = run(clock, engine.Engine(owner_settings(), SR), {effect: 0.8}, 1.6)
    tested = engine.Engine(owner_settings(), SR)
    tested.test(effect)
    x = run(clock, tested, {}, 2.2)                     # straight on, one clock
    playing, after = slice(0, int(1.48 * SR)), slice(int(1.55 * SR), int(1.6 * SR))
    assert rms(held[playing]) > 0.05
    np.testing.assert_allclose(x[playing], held[playing])     # at 0.8 ...
    assert rms(x[after]) < 0.7 * rms(held[after])             # ... for 1.5 s ...
    assert not x[-N:].any()                                   # ... then the fade


def _limited_run(clock, peak):
    """Hold the tuning tone with the master set so its loudest sample before the
    limiter is `peak` of full scale (found from a quiet run; the sound is linear
    in the master). Returns the engine and what it played."""
    def tone(master):
        s = owner_settings()
        s["master"], s["tone_level"] = master, 1.0
        e = engine.Engine(s, SR)
        e.tone(40.0)
        return e, run(clock, e, {}, 2.0)

    probe = tone(0.1)[1]
    return tone(0.1 * peak / float(np.max(np.abs(probe))))


def test_a_light_touch_of_the_limiter_is_not_reported(clock):
    """Turning the sound down by half a decibel is still done, but is not worth
    a warning on the page."""
    e, x = _limited_run(clock, 1.01)
    assert abs(float(np.max(np.abs(x))) - engine.CEILING) < 1e-9
    assert e.limited_at == 0.0


def test_a_heavy_hand_of_the_limiter_is_reported(clock):
    e, x = _limited_run(clock, 1.25)
    assert abs(float(np.max(np.abs(x))) - engine.CEILING) < 1e-9
    assert e.limited_at > 0.0
