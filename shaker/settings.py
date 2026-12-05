"""User settings: defaults, validation, and a small JSON file on disk.

Everything the UI can change lives here. The engine and the telemetry sink read
the live dict directly, so a slider move takes effect on the next audio block
without any restart.
"""
from __future__ import annotations

import copy
import json
import pathlib
import threading
from typing import Any

# The effects, in the order the UI shows them. `kind` decides how the engine
# renders it: "hit" effects are one-shot thumps, "level" effects are continuous.
# `group` is the heading it sits under: "ship" (in a ship) or "foot" (on foot).
# An effect starts switched on unless it says `"on": False`.
EFFECTS: dict[str, dict[str, Any]] = {
    "shipgun":   {"kind": "hit",   "gain": 0.35, "group": "ship", "label": "Ship guns",
                  "hint": "A kick for each shot from the ship's guns."},
    "missile":   {"kind": "hit",   "gain": 0.70, "group": "ship", "label": "Missile launch",
                  "hint": "A clunk as the missile drops, then the rush of it leaving."},
    "explosion": {"kind": "hit",   "gain": 0.72, "group": "ship", "label": "Explosions",
                  "hint": "A deep boom when a missile or a ship blows up near you, at the strength the game reports."},
    "impact":    {"kind": "hit",   "gain": 0.80, "group": "ship", "label": "Impacts",
                  "hint": "A heavy thump when the ship hits something."},
    "hit_taken": {"kind": "hit",   "gain": 0.65, "group": "ship", "label": "Hits taken",
                  "hint": "A dull thud each time your ship is shot."},
    "thrust":    {"kind": "level", "gain": 0.12, "group": "ship", "label": "Thrust",
                  "hint": "Rumble that follows how hard the engines are pushing."},
    "speed":     {"kind": "level", "gain": 0.08, "group": "ship", "label": "Speed hum",
                  "hint": "A steady low hum that rises with speed."},
    "maneuver":  {"kind": "level", "gain": 0.18, "group": "ship", "label": "Maneuvering",
                  "hint": "A flutter while the ship is rotating quickly."},
    "gforce":    {"kind": "level", "gain": 0.18, "group": "ship", "label": "G-force",
                  "hint": "A heavy rumble while hard turns and burns press you into the seat."},
    "idle":      {"kind": "level", "gain": 0.25, "group": "ship", "label": "Engine idle",
                  "on": False,
                  "hint": "A low, steady hum while the ship is powered."},
    "quantum":   {"kind": "level", "gain": 0.25, "group": "ship", "label": "Quantum travel",
                  "hint": "The drive winding up, a hum for the length of the jump, and "
                          "a thump as the ship drops out."},
    "wormhole":  {"kind": "level", "gain": 0.55, "group": "ship", "label": "Wormhole",
                  "hint": "The pull at a jump point and the buffeting inside the "
                          "tunnel, at the strength the game reports."},
    "power":     {"kind": "hit",   "gain": 0.45, "group": "ship", "label": "Power on / off",
                  "hint": "A rising rumble as the ship powers up, a falling one as it "
                          "shuts down."},
    "gear":      {"kind": "hit",   "gain": 0.60, "group": "ship", "label": "Landing gear",
                  "hint": "A clunk as the gear starts and as it locks, with the motor "
                          "ticking in between."},
    "vtol":      {"kind": "level", "gain": 0.25, "group": "ship", "label": "VTOL",
                  "hint": "A motor whir while the engines swing for VTOL, and a clunk "
                          "as they lock."},
    "turret":    {"kind": "level", "gain": 0.18, "group": "ship", "label": "Turret turning",
                  "hint": "A motor hum that follows how fast you turn a turret."},
    "ship":      {"kind": "hit",   "gain": 0.35, "group": "ship", "label": "Ship events",
                  "hint": "A clunk when you take or leave a seat, or toggle decoupled mode."},
    "weapon":    {"kind": "hit",   "gain": 0.35, "group": "foot", "label": "Hand-held weapons",
                  "hint": "A kick for each shot, sized by the recoil the game reports."},
    "footstep":  {"kind": "hit",   "gain": 0.19, "group": "foot", "label": "Footsteps",
                  "on": False,
                  "hint": "A light tap for each step, softer for gentle steps."},
    "landing":   {"kind": "hit",   "gain": 0.30, "group": "foot", "label": "Landings",
                  "hint": "A thump when you land after a jump or a fall, harder the further you fell."},
    "eva":       {"kind": "level", "gain": 0.28, "group": "foot", "label": "EVA thrusters",
                  "hint": "A soft rumble while your suit's thrusters push, stronger when they brake."},
    "heartbeat": {"kind": "hit",   "gain": 0.22, "group": "foot", "label": "Heartbeat",
                  "on": False,
                  "hint": "Your character's pulse, once it climbs past the threshold. "
                          "It also plays while you are seated."},
}

# Live A/B switches for the feel of the shaker. Off is the current behaviour (A),
# on is the alternative (B). The page shows these labels and hints.
FEEL: dict[str, dict[str, str]] = {
    "hit_rumble": {"label": "Hit rumble",
                   "hint": "B: a burst of hits builds one rumble instead of a stream of thuds."},
    "size_pitch": {"label": "Bigger feels deeper",
                   "hint": "B: hits, explosions and impacts are pitched by how hard they are."},
    "g_drop": {"label": "G-force drops the tone",
               "hint": "B: pulling G slides the whole rumble down."},
    "steady_maneuver": {"label": "Steady maneuvering",
                        "hint": "B: a plain tone for turning, without the flutter."},
    "rough_thrust": {"label": "Rough thrust",
                     "hint": "B: thrust gets an engine-like roughness."},
    "cut_through": {"label": "Incoming hits cut through",
                    "hint": "B: your own gun kicks step back while you are being hit."},
    "calm_fire": {"label": "Calmer sustained fire",
                  "hint": "B: a long burst settles to a lighter, even patter."},
    "fewer_at_once": {"label": "Fewer things at once",
                      "hint": "B: only the most important hums play, at most the number you set; "
                              "drag the rows in each section to set what matters most."},
    "steady_ducking": {"label": "Steady ducking",
                       "hint": "B: hits dip the hums without pumping; your own guns dip them "
                               "only as far as the slider below."},
}

# Most important first, per section. Used by the "fewer at once" switch.
DEFAULT_ORDER: dict[str, list[str]] = {
    "ship": ["shipgun", "missile", "explosion", "impact", "hit_taken", "gforce", "maneuver",
             "thrust", "vtol", "turret", "quantum", "wormhole", "speed", "idle", "power",
             "gear", "ship"],
    "foot": [k for k, v in EFFECTS.items() if v["group"] == "foot"],
}


def effect_order(settings: dict[str, Any], group: str) -> list[str]:
    """The saved priority order of a section, complete and without strangers.

    Unknown ids and repeats are dropped; ids the saved list lacks follow in the
    default order, and any the default order lacks too (a new effect, or a
    section without one) come last, in EFFECTS order. A section with no
    effects gives an empty list.
    """
    saved = (settings.get("order") or {}).get(group)
    members = {k for k, v in EFFECTS.items() if v["group"] == group}
    out: list[str] = []
    for k in saved if isinstance(saved, list) else []:
        if isinstance(k, str) and k in members and k not in out:
            out.append(k)
    out += [k for k in DEFAULT_ORDER.get(group, []) if k not in out]
    out += [k for k in EFFECTS if k in members and k not in out]
    return out


DEFAULTS: dict[str, Any] = {
    "device": None,          # output device name; None until the user picks one
    "channels": "both",      # both | left | right
    "master": 0.70,
    "muted": False,
    "check_updates": True,   # look for a newer release once a day
    # The band, the centre and the fader positions above were tuned by feel on
    # a Dayton BST-1 under a seat. Another shaker will want its own; the sweep
    # on the control page finds them.
    "band_low": 22.0,        # Hz; every effect is kept inside this band
    "band_high": 70.0,
    "centre": 31.0,          # Hz; effect pitches are centred on this
    "ducking": 0.65,         # how far hits push the continuous rumble down
    "gun_ducking": 0.0,      # ... and your own guns, with "steady_ducking" on
    "heartbeat_min_bpm": 96.0,
    "tone_level": 0.60,      # strength of the tuning tone and sweep, before master
    "tone_pulsed": False,    # tuning tone as a train of thumps instead of steady
    "feel_b": {k: False for k in FEEL},   # live A/B switches: off is A, on is B
    "hum_cap": 3,            # most continuous effects per section with "fewer_at_once" on
                             # (a hum under test always plays)
    "order": copy.deepcopy(DEFAULT_ORDER),
    "effects": {k: {"gain": v["gain"], "on": v.get("on", True)} for k, v in EFFECTS.items()},
    # What counts as "full strength" for each telemetry signal. These are
    # estimates from a handful of recordings; edit shaker.json to change them.
    "reference": {
        "accel": 120.0,      # m/s^2 of thrust (an Arrow: 126, or 195 boosting)
        "speed": 300.0,      # m/s
        "turn_rate": 1.5,    # rad/s of rotation
        "turret_rate": 1.4,  # rad/s of turret turning
        "recoil": 0.06,
        "impact": 10.0,      # the game's own impact event
        "hit_taken": 15.0,   # size of the game's hit-taken vector (2 to 19 seen)
        "bump": 100.0,       # m/s^2 beyond what the thrusters asked for: a collision
        "gforce": 200.0,     # m/s^2 of sustained acceleration: a hard turn reads about 206
        "landing": 12.0,     # m/s of downward speed on touchdown for a full-strength landing
        "eva_thrust": 12.0,  # m/s^2 of suit-thruster push for full strength (thrusting reads 3.5, braking 8 to 17)
        "wreck": 40.0,       # m/s lost in one frame for a full-strength impact
    },
}


def _clamp(v: Any, lo: float, hi: float, fallback: float) -> float:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return fallback
    if f != f:  # NaN
        return fallback
    return max(lo, min(hi, f))


class Settings:
    """A validated settings dict, saved to disk on every change."""

    def __init__(self, path: pathlib.Path) -> None:
        self.path = path
        self._lock = threading.Lock()
        self.data: dict[str, Any] = copy.deepcopy(DEFAULTS)
        self.load()

    def load(self) -> None:
        if not self.path.exists():
            return
        try:
            stored = json.loads(self.path.read_text(encoding="utf8"))
        except (OSError, json.JSONDecodeError):
            return
        if isinstance(stored, dict):
            self.update(stored, save=False)

    def update(self, patch: dict[str, Any], save: bool = True) -> None:
        """Merge a partial dict, ignoring unknown keys and clamping values."""
        with self._lock:
            d = self.data
            if "device" in patch:
                dev = patch["device"]
                d["device"] = str(dev) if dev else None
            if patch.get("channels") in ("both", "left", "right"):
                d["channels"] = patch["channels"]
            if "master" in patch:
                d["master"] = _clamp(patch["master"], 0.0, 1.0, d["master"])
            if "muted" in patch:
                d["muted"] = bool(patch["muted"])
            if "check_updates" in patch:
                d["check_updates"] = bool(patch["check_updates"])
            if "ducking" in patch:
                d["ducking"] = _clamp(patch["ducking"], 0.0, 1.0, d["ducking"])
            if "gun_ducking" in patch:
                d["gun_ducking"] = _clamp(patch["gun_ducking"], 0.0, 1.0, d["gun_ducking"])
            if "heartbeat_min_bpm" in patch:
                d["heartbeat_min_bpm"] = _clamp(
                    patch["heartbeat_min_bpm"], 0.0, 200.0, d["heartbeat_min_bpm"])
            if "tone_level" in patch:
                d["tone_level"] = _clamp(patch["tone_level"], 0.0, 1.0, d["tone_level"])
            if "tone_pulsed" in patch:
                d["tone_pulsed"] = bool(patch["tone_pulsed"])
            if "centre" in patch:
                d["centre"] = _clamp(patch["centre"], 20.0, 80.0, d["centre"])
            lo = _clamp(patch.get("band_low", d["band_low"]), 10.0, 120.0, d["band_low"])
            hi = _clamp(patch.get("band_high", d["band_high"]), 20.0, 200.0, d["band_high"])
            if hi < lo + 5.0:  # keep a usable band whichever end moved
                if "band_low" in patch and "band_high" not in patch:
                    lo = hi - 5.0
                else:
                    hi = lo + 5.0
            d["band_low"], d["band_high"] = lo, hi

            feel = patch.get("feel_b")
            if isinstance(feel, dict):
                for name, val in feel.items():
                    if name in d["feel_b"]:
                        d["feel_b"][name] = bool(val)

            if "hum_cap" in patch:
                cap = _clamp(patch["hum_cap"], 1, 6, d["hum_cap"])
                d["hum_cap"] = int(round(cap))

            order = patch.get("order")
            if isinstance(order, dict):
                for group, ids in order.items():
                    if group in DEFAULT_ORDER and isinstance(ids, list):
                        d["order"][group] = effect_order({"order": {group: ids}}, group)

            effects = patch.get("effects")
            if isinstance(effects, dict):
                for name, val in effects.items():
                    if name in d["effects"] and isinstance(val, dict):
                        cur = d["effects"][name]
                        if "gain" in val:
                            cur["gain"] = _clamp(val["gain"], 0.0, 1.0, cur["gain"])
                        if "on" in val:
                            cur["on"] = bool(val["on"])

            ref = patch.get("reference")
            if isinstance(ref, dict):
                for name, val in ref.items():
                    if name in d["reference"]:
                        d["reference"][name] = _clamp(
                            val, 1e-4, 1e6, d["reference"][name])
            if save:
                self._save_locked()

    def _save_locked(self) -> None:
        try:
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.data, indent=2), encoding="utf8")
            tmp.replace(self.path)
        except OSError:
            pass  # a read-only folder must not take the audio path down

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return copy.deepcopy(self.data)
