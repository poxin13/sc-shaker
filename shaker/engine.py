"""The effect engine: turns levels and triggers into one mono shaker signal.

A bass shaker is a single channel with a narrow useful band (roughly 20-80 Hz),
so everything here is built from sine partials inside that band rather than
from filtered noise -- there is nothing above the band to waste amplifier power
on, and no filter state to click when a setting changes.

Two kinds of effect:

    hit    a one-shot thump (shot, impact, footstep, heartbeat, ship clunk),
           a decaying sine whose pitch drops as it rings out
    level  a continuous tone whose loudness follows a telemetry value
           (thrust, speed, maneuvering)

With one transducer everything sums into the same piece of metal, so a steady
rumble masks the hits that matter. Hits therefore duck the continuous effects
for a moment, and the final sum goes through a limiter that turns the level
down rather than clipping, so stacked effects stay clean sine-like motion
instead of becoming a square wave that only heats the voice coil.

`render()` is called from the audio thread. Other threads only ever append to
a deque (`trigger`) or assign a float (`set_level`), so no lock is held while
audio is being produced.
"""
from __future__ import annotations

import collections
import math
import random
import time
from typing import Any

import numpy as np

from .settings import EFFECTS, effect_order

TWO_PI = 2.0 * math.pi
ATTACK = 0.002          # s; softens the very first samples of a hit
STALE_AFTER = 0.35      # s; a level with no fresh telemetry fades to silence
LEVEL_TAU = 0.06        # s; smoothing of level changes
DUCK_RELEASE = 0.18     # s; how quickly the rumble returns after a hit
CEILING = 0.95          # the limiter holds peaks to this fraction of full scale
LIMIT_RELEASE = 0.25    # s; how quickly the limiter lets go again
NOMINAL_CENTRE = 40.0   # Hz; the effect pitches below are written around this
SWEEP_LOW, SWEEP_HIGH = 10.0, 100.0   # Hz; wider than any sensible band, on purpose
SWEEP_SECONDS = 30.0
SWEEP_LEVEL = 0.6       # before the master fader; settings["tone_level"] overrides
TONE_LOW, TONE_HIGH = 10.0, 120.0     # Hz; the tuning tone's range
TONE_TIMEOUT = 20.0     # s; the tuning tone stops by itself after this long untouched
PULSE_PERIOD = 0.5      # s between thumps when the tuning tone is pulsed
PULSE_DECAY = 0.08      # s; how quickly each of those thumps dies away
SCOPE_RATE = 1500       # Hz; plenty for a signal that stops at ~80 Hz
SCOPE_SECONDS = 2.0

# name -> voices (delay s, start Hz, end Hz, pitch glide s, decay s, amplitude)
HITS: dict[str, list[tuple[float, float, float, float, float, float]]] = {
    "weapon":    [(0.00, 62.0, 42.0, 0.030, 0.055, 1.00)],
    "shipgun":   [(0.00, 56.0, 36.0, 0.035, 0.070, 1.00)],    # lower and longer
    "missile":  [(0.00, 60.0, 36.0, 0.040, 0.090, 1.00),     # rack release
                  (0.07, 30.0, 54.0, 0.250, 0.300, 0.75)],    # motor, pitch rising
    "explosion": [(0.00, 50.0, 24.0, 0.120, 0.450, 1.00),
                  (0.05, 34.0, 26.0, 0.300, 0.600, 0.60)],
    "impact":    [(0.00, 58.0, 26.0, 0.080, 0.260, 1.00),
                  (0.00, 36.0, 30.0, 0.100, 0.300, 0.45)],
    "hit_taken": [(0.00, 46.0, 30.0, 0.040, 0.090, 1.00)],
    "footstep":  [(0.00, 70.0, 48.0, 0.020, 0.035, 0.70)],
    "landing":   [(0.00, 54.0, 28.0, 0.060, 0.180, 1.00)],
    "heartbeat": [(0.00, 50.0, 38.0, 0.030, 0.060, 1.00),
                  (0.16, 46.0, 36.0, 0.030, 0.055, 0.65)],
    "ship":      [(0.00, 58.0, 34.0, 0.050, 0.110, 0.90)],
    "gear":      [(0.00, 52.0, 32.0, 0.040, 0.090, 1.00)],
    "vtol":      [(0.00, 50.0, 32.0, 0.040, 0.100, 0.90)],
    "power":     [(0.00, 26.0, 50.0, 0.550, 0.600, 0.90),     # spooling up
                  (0.45, 44.0, 54.0, 0.300, 0.450, 0.60),
                  (1.10, 58.0, 36.0, 0.040, 0.090, 0.70)],    # systems latch
    "power.off": [(0.00, 58.0, 36.0, 0.040, 0.080, 0.60),     # contactor
                  (0.03, 50.0, 22.0, 0.600, 0.700, 1.00)],    # spooling down
    # The two below belong to continuous effects and share their faders.
    "wormhole":  [(0.00, 48.0, 28.0, 0.070, 0.200, 0.90)],    # a buffet in the tunnel
    "quantum":   [(0.00, 24.0, 58.0, 0.450, 0.550, 1.00),     # the drive winding up
                  (0.42, 56.0, 30.0, 0.060, 0.200, 0.80)],    # and letting go
    "quantum.exit": [(0.00, 60.0, 24.0, 0.120, 0.380, 1.00)], # dropping out
}

# "rumble" is an internal level (the hit rumble of the A/B switch hit_rumble):
# not an effect of its own, it plays under the hits-taken fader.
_FADER = {"rumble": "hit_taken"}
LEVELS = tuple(k for k, v in EFFECTS.items() if v["kind"] == "level") + ("rumble",)


def section_of(level: str) -> str:
    """The section (EFFECTS group) a continuous level sits in; the hit rumble
    sits with Hits taken."""
    return EFFECTS[_FADER.get(level, level)]["group"]


def hums(section: str) -> tuple[str, ...]:
    """The continuous levels of a section, in LEVELS order (the ship's include
    the hit rumble)."""
    return tuple(k for k in LEVELS if section_of(k) == section)

# Switch fewer_at_once: at most settings["hum_cap"] hums of each section play
# together (a hum under test always plays). A hum competes once its level is
# above HUM_THRESH; its score is the level, less for each place the owner
# ranks it down (PLACE_WEIGHT per place), more for one already kept
# (KEEP_MARGIN). The rest glide out over CAP_GLIDE seconds.
HUM_THRESH = 0.1
PLACE_WEIGHT = 0.75
KEEP_MARGIN = 1.5
CAP_GLIDE = 0.4
DEFAULT_HUM_CAP = 3

# The pitch each continuous effect pulls the shared tone towards, written around
# NOMINAL_CENTRE: (Hz at level 0, Hz more at level 1).
LEVEL_PITCH: dict[str, tuple[float, float]] = {
    "thrust":   (28.0, 14.0),     # climbs with load
    "speed":    (24.0, 14.0),
    "maneuver": (46.0, 0.0),
    "gforce":   (24.0, 6.0),
    "idle":     (26.0, 0.0),
    "quantum":  (32.0, 0.0),
    "vtol":     (36.0, 6.0),
    "turret":   (40.0, 8.0),
    "eva":      (44.0, 6.0),
    "wormhole": (30.0, 8.0),
    "rumble":   (30.0, 6.0),      # the hit rumble
}
PITCHED_BY_SIZE = ("hit_taken", "explosion", "impact")   # feel switch size_pitch
STEADY_SWELL = math.sqrt(0.55 ** 2 + 0.45 ** 2 / 2)   # RMS of the flutter, so steady is as loud
TURN_DEPTH_TIME = 0.1   # s; how long the maneuver flutter takes to fade in or out
HARMONIC_FADE = 0.9     # the shared tone's 2nd harmonic fades out from this x band_high
QUANTUM_DRIFT_HZ = 0.2  # how slowly the colour of the quantum hum drifts
ROUGH_STEP = 0.125      # s; how often rough thrust picks a new pitch to wander to
ROUGH_DEPTH = 2.0       # Hz; how far at full thrust (feel switch rough_thrust)
G_DROP_PITCH = (32.0, -12.0)   # feel switch g_drop: G-force pulls the tone down
G_DROP_WEIGHT = 3.0
# Feel switch steady_ducking: the rumble dips for the whole burst, not hit by hit.
DUCK_FULL = ("explosion", "impact", "hit_taken", "landing")   # these duck at full weight
DUCK_LIGHT = 0.3        # every other one-shot ducks at this share of its level
GUNS = ("shipgun", "weapon")   # your own guns: they dip by the gun_ducking setting instead
DUCK_HOLD = 0.15        # s; the dip holds this long after a peak
DUCK_HOLD_BURST = 0.45  # s; ... and this long inside a burst of thuds
BURST_WINDOW = 0.6      # s; a thud this soon after another is part of a burst
DUCK_RELEASE_B = 0.15   # s; how quickly the rumble returns once the hold is over
# Feel switch cut_through: guns step back while these ring out.
IMPORTANT = ("hit_taken", "explosion", "impact")
CUT_THROUGH_GUNS = GUNS
CUT_THROUGH_SCALE = 0.3


class _Voice:
    __slots__ = ("effect", "f0", "f1", "glide", "decay", "amp", "pos")

    def __init__(self, effect: str, f0: float, f1: float, glide: float,
                 decay: float, amp: float, pos: int) -> None:
        self.effect, self.f0, self.f1 = effect, f0, f1
        self.glide, self.decay, self.amp, self.pos = glide, decay, amp, pos

    def render(self, out: np.ndarray, sr: float) -> bool:
        """Add this voice into `out`. Returns False once it has rung out."""
        n = out.shape[0]
        start = max(0, -self.pos)          # a delayed voice starts mid-block
        if start < n:
            t = np.arange(self.pos + start, self.pos + n) / sr
            env = np.exp(-t / self.decay) * np.minimum(1.0, t / ATTACK)
            phase = TWO_PI * (self.f1 * t + (self.f0 - self.f1) * self.glide
                              * (1.0 - np.exp(-t / self.glide)))
            out[start:] += self.amp * env * np.sin(phase)
        self.pos += n
        return self.pos / sr < 7.0 * self.decay


class _Osc:
    """A phase-continuous sine whose frequency glides between blocks."""

    __slots__ = ("phase", "freq")

    def __init__(self) -> None:
        self.phase = 0.0
        self.freq: float | None = None

    def phases(self, freq: float, n: int, sr: float) -> np.ndarray:
        """The next `n` phases, in radians; sin(k * phases) is its k-th harmonic."""
        prev = self.freq if self.freq is not None else freq
        f = prev + (freq - prev) * (np.arange(1, n + 1) / n)
        ph = self.phase + np.cumsum(TWO_PI * f / sr)
        self.phase = float(ph[-1] % TWO_PI)
        self.freq = freq
        return ph

    def render(self, freq: float, n: int, sr: float) -> np.ndarray:
        return np.sin(self.phases(freq, n, sr))


def _ramp(a: float, b: float, n: int) -> np.ndarray | float:
    if a == b:
        return a
    return a + (b - a) * (np.arange(1, n + 1) / n)


def _colour(share: float) -> tuple[float, float]:
    """Weights of a fundamental and its 2nd harmonic when the harmonic has
    `share` of the amplitude, scaled so that the power is the same at any share."""
    norm = math.hypot(1.0 - share, share)
    return (1.0 - share) / norm, share / norm


class Engine:
    def __init__(self, settings: dict[str, Any], sample_rate: float = 48000.0) -> None:
        self.s = settings                 # the live settings dict, read each block
        self.sr = float(sample_rate)

        self._pending: collections.deque = collections.deque()
        self._voices: list[_Voice] = []

        # Continuous levels: what telemetry asked for, when, and where we are.
        self._target = {k: 0.0 for k in LEVELS}
        self._stamp = {k: 0.0 for k in LEVELS}
        self._test_until = {k: 0.0 for k in LEVELS}
        self._level = {k: 0.0 for k in LEVELS}
        self._amp = {k: 0.0 for k in LEVELS}      # level x gain, last block
        self._cap_gain = {k: 1.0 for k in LEVELS}  # fewer_at_once: 1 plays, 0 stepped aside
        self._kept: set[str] = set()              # the hums holding a place under the cap

        # The one tone they all play on (see _synth), and how each one sounds.
        self._bed = _Osc()
        self._bed_hz: float | None = None         # its pitch before band(), gliding
        self._part = {k: (0.0, 0.0) for k in LEVELS}   # fundamental, harmonic; last block
        self._turn_lfo = _Osc()
        self._turn_depth = 1.0                    # 1 = flutter, 0 = steady (feel switch)
        self._worm_lfo = _Osc()
        self._drift = 0.0                         # phase of the quantum hum's colour
        self._rng = random.Random(7)              # rough thrust; seeded so tests repeat
        self._rough = 0.0                         # -1..1, the wander so far
        self._rough_target = 0.0
        self._rough_next = 0.0

        self._duck_env = 0.0
        self._duck = 1.0
        self._duck_hold_until = 0.0
        self._gun_env = 0.0             # steady_ducking: your own guns' dip, apart
        self._gun_hold_until = 0.0
        self._burst_until = 0.0                   # a voice made before this is in a burst
        self._last_thud_at = -1e9
        self._important_until = 0.0
        self._master = 0.0
        self._limit = 1.0

        self._sweep_osc = _Osc()
        self._sweep_pos: int | None = None    # samples into the sweep, or not sweeping
        self._sweep_amp = 0.0
        self.sweep_hz: float | None = None    # what the sweep or tone plays now, for the UI
        self.tuning_mode: str | None = None   # "sweep", "tone" or None, for the UI
        self.tone_timed_out = False           # the tone stopped itself, for the UI
        self._tone_hz: float | None = None    # the tuning tone, or not playing
        self._tone_until = 0.0
        self._pulse_pos = 0

        # Read by the UI thread.
        self.activity = {k: 0.0 for k in EFFECTS}
        self.peak = 0.0
        self.limited_at = 0.0
        self._scope_step = max(1, int(round(self.sr / SCOPE_RATE)))
        self._scope_off = 0
        self._scope = np.zeros(int(SCOPE_RATE * SCOPE_SECONDS), dtype=np.float32)
        self._scope_pos = 0

    # -- control side (any thread) ---------------------------------------

    def set_sample_rate(self, sample_rate: float) -> None:
        self.sr = float(sample_rate)
        self._scope_step = max(1, int(round(self.sr / SCOPE_RATE)))

    def trigger(self, effect: str, strength: float = 1.0,
                variant: str | None = None, pitch: float | None = None) -> None:
        """Fire a one-shot effect. `strength` is 0..1.

        A `variant` picks another sound for the same effect, sharing its fader:
        HITS["power.off"] is the "off" variant of "power".

        `pitch` is the strength the switch size_pitch pitches it by (default:
        `strength`): a top-up of a growing hit passes the new total, so it
        sounds as deep as the hit it adds to.
        """
        key = f"{effect}.{variant}" if variant else effect
        if key not in HITS:
            key = effect
        if key in HITS:
            strength = max(0.0, min(1.0, float(strength)))
            pitch = strength if pitch is None else max(0.0, min(1.0, float(pitch)))
            self._pending.append((effect, key, strength, pitch))

    def set_level(self, effect: str, level: float) -> None:
        """Set a continuous effect's level, 0..1. Must be refreshed regularly."""
        if effect in self._target:
            self._target[effect] = max(0.0, min(1.0, float(level)))
            self._stamp[effect] = time.monotonic()

    def test(self, effect: str) -> None:
        """Play an effect at a fixed strength, for tuning without the game."""
        if effect in self._test_until:
            self._test_until[effect] = time.monotonic() + 1.5
        if effect in HITS:
            self.trigger(effect, 0.9)

    def start_sweep(self) -> None:
        """Play one slow tone from SWEEP_LOW to SWEEP_HIGH, in place of the effects.

        For finding where a particular shaker, on a particular seat, is
        strongest and where it starts to knock or buzz.
        """
        self._tone_hz = None
        self.tone_timed_out = False
        self._start_tuning()
        self._sweep_pos = 0

    def stop_sweep(self) -> None:
        self._sweep_pos = None

    def tone(self, hz: float) -> None:
        """Play the tuning tone at `hz`, or move it there, in place of the effects.

        It takes over from a running sweep at once, and stops by itself
        TONE_TIMEOUT seconds after the last call, so a forgotten tone does not
        cook the shaker.
        """
        self._sweep_pos = None
        if self._tone_hz is None:
            self._start_tuning()
        self._tone_hz = min(TONE_HIGH, max(TONE_LOW, float(hz)))
        self._tone_until = time.monotonic() + TONE_TIMEOUT
        self.tone_timed_out = False

    def stop_tone(self) -> None:
        self._tone_hz = None
        self.tone_timed_out = False

    def _start_tuning(self) -> None:
        if not self._sweep_amp:
            # From silence: a fresh oscillator, and the first thump of a pulsed
            # tone straight away. From a tone that is still sounding, keep both,
            # so the change of pitch is a glide rather than a click.
            self._sweep_osc = _Osc()
            self._pulse_pos = 0

    def silence(self) -> None:
        for k in LEVELS:
            self._target[k] = 0.0
        self._pending.clear()

    # -- audio side ------------------------------------------------------

    def _b(self, key: str) -> bool:
        """A feel A/B switch; read each block so a flip applies at once."""
        fb = self.s.get("feel_b")
        return bool(fb.get(key)) if isinstance(fb, dict) else False

    def _gain(self, effect: str) -> float:
        e = self.s["effects"][_FADER.get(effect, effect)]
        return float(e["gain"]) if e["on"] else 0.0

    def render(self, n: int) -> np.ndarray:
        """Produce the next `n` samples, mono, within -1..1."""
        now = time.monotonic()
        if self._idle(now):
            # Nothing is sounding: skip the synthesis. The app spends most of
            # its life here, waiting for the game.
            self._master = 0.0 if self.s["muted"] else float(self.s["master"])
            out = np.zeros(n)
            peaks = dict.fromkeys(EFFECTS, 0.0)
        else:
            out, peaks = self._synth(n, now)

        # ---- meters for the UI ----
        for k in EFFECTS:
            self.activity[k] = max(peaks[k], self.activity[k] * 0.80)
        self.peak = max(float(np.max(np.abs(out))), self.peak * 0.90)
        if self.peak < 1e-4:
            self.peak = 0.0
        dec = out[self._scope_off::self._scope_step]
        self._scope_off = (self._scope_off - n) % self._scope_step
        size = self._scope.shape[0]
        dec = dec[-size:]
        m = dec.shape[0]
        if m:
            idx = (self._scope_pos + np.arange(m)) % size
            self._scope[idx] = dec
            self._scope_pos = (self._scope_pos + m) % size
        return out

    def _idle(self, now: float) -> bool:
        if (self._voices or self._pending or self._sweep_pos is not None or self._sweep_amp
                or self._tone_hz is not None):
            return False
        if self._duck_env > 1e-4 or self._gun_env > 1e-4 or self._limit < 0.999:
            return False
        for k in LEVELS:
            if self._amp[k] or self._level[k] or now < self._test_until[k]:
                return False
            if self._target[k] and now - self._stamp[k] <= STALE_AFTER:
                return False
        return True

    def _synth(self, n: int, now: float) -> tuple[np.ndarray, dict[str, float]]:
        sr = self.sr
        s = self.s
        lo, hi = float(s["band_low"]), float(s["band_high"])
        block = n / sr

        # Pitches are written around NOMINAL_CENTRE and moved to wherever this
        # shaker is strongest, then held inside the band.
        shift = float(s["centre"]) / NOMINAL_CENTRE

        def band(f: float) -> float:
            return min(max(f * shift, lo), hi)

        # ---- hits ----
        # A hit rumble that can be heard counts as a hit still sounding (switch
        # cut_through): under hit_rumble only the first hit of a burst thuds.
        if (self._level["rumble"] * self._cap_gain["rumble"] > HUM_THRESH
                and self._gain("rumble") > 0.0):
            self._important_until = max(self._important_until, now + 0.15)
        size_pitch = self._b("size_pitch")
        new_thuds: set[str] = set()      # effects that made a sound this block
        while self._pending:
            effect, key, strength, pitch = self._pending.popleft()
            if self._gain(effect):          # a muted or switched-off effect makes no sound
                if now - self._last_thud_at <= BURST_WINDOW:
                    self._burst_until = now + BURST_WINDOW
                self._last_thud_at = now
                new_thuds.add(effect)
                if effect in IMPORTANT:
                    span = max(0.15, 3.0 * max(v[4] for v in HITS[key]))
                    self._important_until = max(self._important_until, now + span)
                elif (effect in CUT_THROUGH_GUNS and now < self._important_until
                      and self._b("cut_through")):
                    strength *= CUT_THROUGH_SCALE
            # Switch size_pitch: a bigger hit sounds deeper, a small one higher.
            deeper = 1.15 - 0.30 * pitch if size_pitch and effect in PITCHED_BY_SIZE else 1.0
            for delay, f0, f1, glide, decay, amp in HITS[key]:
                f0, f1 = f0 * deeper, f1 * deeper
                self._voices.append(_Voice(effect, band(f0), band(f1), glide, decay,
                                           amp * strength, -int(delay * sr)))
        hits = np.zeros(n)
        peaks = {k: 0.0 for k in EFFECTS}
        duck_in = thud_in = gun_in = gun_thud = 0.0
        if self._voices:
            buses: dict[str, np.ndarray] = {}
            alive = []
            for v in self._voices:
                bus = buses.get(v.effect)
                if bus is None:
                    bus = buses[v.effect] = np.zeros(n)
                if v.render(bus, sr):
                    alive.append(v)
            self._voices = alive[-48:]      # a runaway trigger source cannot pile up
            for effect, bus in buses.items():
                g = self._gain(effect)
                if g:
                    bus *= g
                    hits += bus
                    peaks[effect] = float(np.max(np.abs(bus)))
                    if effect in GUNS:
                        gun_in = max(gun_in, peaks[effect])
                        if effect in new_thuds:
                            gun_thud = max(gun_thud, peaks[effect])
                        continue
                    weighted = peaks[effect] * (1.0 if effect in DUCK_FULL else DUCK_LIGHT)
                    duck_in = max(duck_in, weighted)
                    if effect in new_thuds:
                        thud_in = max(thud_in, weighted)

        # ---- continuous levels ----
        # They all play on one shared tone, a fundamental and its 2nd harmonic,
        # and each effect only adds to how strongly the two sound. Effects on
        # tones of their own a few Hz apart beat against each other, which is
        # felt as a pulse; on one tone they cannot. The tone's pitch is the
        # average of the pitches the effects ask for, weighted by loudness.
        alpha = 1.0 - math.exp(-block / LEVEL_TAU)
        pull = weight = 0.0
        g_drop = self._b("g_drop")
        for k in LEVELS:
            if now < self._test_until[k]:
                target = 0.8
            elif now - self._stamp[k] > STALE_AFTER:
                target = 0.0
            else:
                target = self._target[k]
            level = self._level[k] + (target - self._level[k]) * alpha
            if level < 1e-4 and target == 0.0:
                level = 0.0
            self._level[k] = level
        # Switch fewer_at_once: with more hums than the cap, only the strongest
        # (by the owner's order) keep playing; the others glide out, and back.
        cap_gain = self._cap_gain
        if self._b("fewer_at_once"):
            try:
                cap = int(s.get("hum_cap", DEFAULT_HUM_CAP))
            except (TypeError, ValueError):
                cap = DEFAULT_HUM_CAP
            # Each section keeps up to `cap` hums of its own; a hum being tried
            # (engine.test) is left out, so it always plays. A switched-off hum
            # takes no place (like a muted thud, it counts for nothing); one
            # merely turned down keeps its priority.
            sections: dict[str, list[str]] = {}
            for k in LEVELS:
                if (self._level[k] > HUM_THRESH and now >= self._test_until[k]
                        and self._gain(k) > 0.0):
                    sections.setdefault(section_of(k), []).append(k)
            kept_now: set[str] = set()
            competing: set[str] = set()
            for group, live in sections.items():
                if len(live) > cap:
                    place = {("rumble" if m == "hit_taken" else m): i
                             for i, m in enumerate(
                                 m for m in effect_order(s, group)
                                 if m == "hit_taken" or m in LEVELS)}
                    last = len(place)           # a hum the order lacks ranks last
                    live.sort(key=lambda k: (
                        -self._level[k] * PLACE_WEIGHT ** place.get(k, last)
                        * (KEEP_MARGIN if k in self._kept else 1.0),
                        place.get(k, last)))
                    kept_now.update(live[:cap])
                    competing.update(live)
                else:
                    kept_now.update(live)
            self._kept = kept_now
            step = block / CAP_GLIDE
            for k in LEVELS:
                goal = 0.0 if k in competing and k not in self._kept else 1.0
                cap_gain[k] += max(-step, min(step, goal - cap_gain[k]))
        elif self._kept or any(g != 1.0 for g in cap_gain.values()):
            self._kept = set()
            step = block / CAP_GLIDE
            for k in LEVELS:
                cap_gain[k] += max(-step, min(step, 1.0 - cap_gain[k]))
        capped = any(g != 1.0 for g in cap_gain.values())
        for k in LEVELS:
            level = self._level[k]
            amp = self._amp[k] = level * self._gain(k)
            if capped:
                amp = self._amp[k] = amp * cap_gain[k]
            if amp:
                if g_drop and k == "gforce":
                    # Switch g_drop: G-force pulls the whole tone down, firmly.
                    low, rise = G_DROP_PITCH
                    w = G_DROP_WEIGHT * amp
                else:
                    low, rise = LEVEL_PITCH[k]
                    w = amp
                pull += w * (low + rise * level)
                weight += w
        if weight:                  # with nothing playing, the tone keeps its pitch
            want = pull / weight
            hz = self._bed_hz
            self._bed_hz = want if hz is None else hz + (want - hz) * alpha
        # Switch steady_maneuver: the flutter glides away (and back) rather than
        # cutting, so flipping it mid-play does not click.
        turn_goal = 0.0 if self._b("steady_maneuver") else 1.0
        step = block / TURN_DEPTH_TIME
        self._turn_depth += max(-step, min(step, turn_goal - self._turn_depth))
        # Switch rough_thrust: the thrust tone wanders a couple of Hz, a new
        # random pitch every ROUGH_STEP. Off, it glides back to nothing.
        if self._b("rough_thrust"):
            if now >= self._rough_next:
                self._rough_target = self._rng.uniform(-1.0, 1.0)
                self._rough_next = now + ROUGH_STEP
        else:
            self._rough_target = 0.0
        self._rough += (self._rough_target - self._rough) * min(1.0, block / ROUGH_STEP)
        if self._rough_target == 0.0 and abs(self._rough) < 1e-6:
            self._rough = 0.0                   # exactly off again, so A is exact
        cont = np.zeros(n)
        if weight or any(a or b for a, b in self._part.values()):
            f = band(self._bed_hz)
            if self._rough != 0.0 and self._gain("thrust") > 0.0:
                # Only as rough as thrust is audible: nothing while it is
                # switched off or stepped aside by the cap.
                depth = ROUGH_DEPTH * self._level["thrust"] * cap_gain["thrust"]
                f = min(max(f + depth * self._rough, lo), hi)
            phase = self._bed.phases(f, n, sr)
            fund, second = np.sin(phase), np.sin(2.0 * phase)
            # Nothing outside the band is ever sent to the shaker (the page
            # promises it), so the harmonic fades out as it climbs from
            # HARMONIC_FADE x band_high and is gone by band_high itself.
            keep = min(1.0, max(0.0, (hi - 2.0 * f) / ((1.0 - HARMONIC_FADE) * hi)))
            for k in LEVELS:
                level, amp, prev = self._level[k], self._amp[k], self._part[k]
                if amp == 0.0 and prev == (0.0, 0.0):
                    continue
                swell = None
                if k == "thrust":
                    # A little more of the harmonic as the load climbs; 0.65 is
                    # about as loud as the three-partial rumble it replaced.
                    w1, w2 = (0.65 * w for w in _colour(0.15 + 0.10 * level))
                elif k == "quantum":
                    # A steady hum whose colour drifts slowly, a little like the
                    # wormhole but without its surge; 0.73 is about as loud as
                    # the two-tone hum it replaced.
                    self._drift = (self._drift + TWO_PI * QUANTUM_DRIFT_HZ * block) % TWO_PI
                    w1, w2 = (0.73 * w for w in _colour(0.225 + 0.075 * math.sin(self._drift)))
                elif k == "vtol":
                    w1, w2 = _colour(0.25)
                elif k == "turret":
                    w1, w2 = _colour(0.20)
                elif k == "wormhole":
                    # A surge that comes faster as the game's intensity climbs.
                    # Kept well under the buffets that share this fader.
                    swell = 0.55 + 0.45 * self._worm_lfo.render(1.3 + 1.7 * level, n, sr)
                    w1, w2 = 0.3 * 0.75, 0.3 * 0.25
                elif k == "maneuver":
                    # A 7 Hz flutter; the LFO runs either way to keep its phase.
                    lfo = self._turn_lfo.render(7.0, n, sr)
                    d = self._turn_depth
                    swell = (1.0 - d) * STEADY_SWELL + d * (0.55 + 0.45 * lfo)
                    w1, w2 = 1.0, 0.0
                else:  # speed: a plain hum
                    w1, w2 = 1.0, 0.0
                part = self._part[k] = (amp * w1, amp * w2 * keep)
                sig = _ramp(prev[0], part[0], n) * fund + _ramp(prev[1], part[1], n) * second
                if swell is not None:
                    sig = sig * swell
                cont += sig
                m = _FADER.get(k, k)
                peaks[m] = max(peaks[m], float(np.max(np.abs(sig))))

        # ---- duck the rumble under hits ----
        if self._b("steady_ducking"):
            # Switch steady_ducking: follow each effect's own level, hold a peak
            # a moment, and let go slowly, never faster than a ringing boom
            # fades. Your own guns keep a dip of their own, as deep as the
            # gun_ducking setting says; the deeper of the two applies.
            # A new thud nearly as strong as the dip renews the hold too (its
            # first-block peak can sit a hair under the last one's).
            hold = DUCK_HOLD_BURST if now < self._burst_until else DUCK_HOLD
            fall = math.exp(-block / DUCK_RELEASE_B)
            if duck_in >= self._duck_env or thud_in >= 0.9 * self._duck_env:
                self._duck_env = max(duck_in, self._duck_env)
                self._duck_hold_until = now + hold
            elif now >= self._duck_hold_until:
                self._duck_env = max(duck_in, self._duck_env * fall)
            if gun_in >= self._gun_env or gun_thud >= 0.9 * self._gun_env:
                self._gun_env = max(gun_in, self._gun_env)
                self._gun_hold_until = now + hold
            elif now >= self._gun_hold_until:
                self._gun_env = max(gun_in, self._gun_env * fall)
            duck = min(
                1.0 - float(s["ducking"]) * min(1.0, self._duck_env / 0.4),
                1.0 - float(s.get("gun_ducking", 0.0)) * min(1.0, self._gun_env / 0.4))
        else:
            hit_peak = float(np.max(np.abs(hits))) if self._voices or hits.any() else 0.0
            self._duck_env = max(hit_peak, self._duck_env * math.exp(-block / DUCK_RELEASE))
            duck = 1.0 - float(s["ducking"]) * min(1.0, self._duck_env / 0.4)
        mix = cont * _ramp(self._duck, duck, n) + hits
        self._duck = duck

        # ---- tuning: the sweep or the tone replaces the effects while it plays ----
        pos = self._sweep_pos
        if pos is not None and pos >= SWEEP_SECONDS * sr:
            pos = self._sweep_pos = None
        if self._tone_hz is not None and now >= self._tone_until:
            self._tone_hz = None
            self.tone_timed_out = True
        if pos is not None:
            done = min(1.0, (pos + n) / (SWEEP_SECONDS * sr))
            hz = SWEEP_LOW * (SWEEP_HIGH / SWEEP_LOW) ** done   # equal time per octave
            self._sweep_pos = pos + n
            mode = "sweep"
        elif self._tone_hz is not None:
            hz, mode = self._tone_hz, "tone"
        else:                                       # just stopped: fade out
            hz, mode = self._sweep_osc.freq or SWEEP_LOW, None
        self.tuning_mode = mode
        self.sweep_hz = hz if mode else None
        if mode or self._sweep_amp > 0.0:
            level = 0.0
            if mode:
                level = min(1.0, max(0.0, float(s.get("tone_level", SWEEP_LEVEL))))
            sig = self._sweep_osc.render(hz, n, sr)
            if s.get("tone_pulsed"):
                sig = sig * self._pulse(n, sr)
            mix = _ramp(self._sweep_amp, level, n) * sig
            self._sweep_amp = level

        # ---- master, limiter ----
        master = 0.0 if s["muted"] else float(s["master"])
        pre = mix * _ramp(self._master, master, n)
        self._master = master
        peak = float(np.max(np.abs(pre)))
        want = 1.0 if peak <= CEILING else CEILING / peak
        if want < self._limit:
            # Clamp down within a millisecond; the clip below covers that edge.
            edge = min(n, max(1, int(sr * 0.001)))
            gain = np.full(n, want)
            gain[:edge] = self._limit + (want - self._limit) * (np.arange(1, edge + 1) / edge)
            self._limit = want
            self.limited_at = now
        else:
            eased = self._limit + (want - self._limit) * (1.0 - math.exp(-block / LIMIT_RELEASE))
            gain = _ramp(self._limit, eased, n)
            self._limit = eased
            if eased < 0.98:
                self.limited_at = now
        out = np.clip(pre * gain, -1.0, 1.0)
        return out, peaks

    def _pulse(self, n: int, sr: float) -> np.ndarray:
        """A train of short thumps, one every PULSE_PERIOD, as a 0..1 envelope."""
        period = max(1, int(PULSE_PERIOD * sr))
        t = ((self._pulse_pos + np.arange(n)) % period) / sr
        self._pulse_pos = (self._pulse_pos + n) % period
        return np.minimum(1.0, t / 0.004) * np.exp(-t / PULSE_DECAY)

    def scope(self, seconds: float = 1.0) -> np.ndarray:
        """The most recent output, oldest first, at SCOPE_RATE."""
        size = self._scope.shape[0]
        m = min(size, int(seconds * SCOPE_RATE))
        idx = (self._scope_pos - m + np.arange(m)) % size
        return self._scope[idx]
