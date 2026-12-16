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
# `group` is the heading it sits under: "ship" (in a ship) or "foot" (on foot);
# `panel` is the column it sits in on the Effects tab.
# An effect starts switched on unless it says `"on": False`.
EFFECTS: dict[str, dict[str, Any]] = {
    "shipgun": {"kind": "hit", "gain": 0.35, "group": "ship", "panel": "weapons",
        "label": "Ship guns",
        "hint": "A kick for each shot from your ship's guns, harder for bigger guns."},
    "missile": {"kind": "hit", "gain": 0.75, "group": "ship", "panel": "weapons",
        "label": "Missile launches",
        "hint": "A clunk as the missile drops, then the rush of it leaving."},
    "countermeasure": {"kind": "hit", "gain": 0.35, "group": "ship", "panel": "weapons",
        "label": "Countermeasures",
        "hint": "A light thump each time you launch a decoy or noise."},
    "explosion": {"kind": "hit", "gain": 0.60, "group": "ship", "panel": "weapons",
        "label": "Explosions",
        "hint": "A deep boom when a missile or a ship blows up near you."},
    "impact": {"kind": "hit", "gain": 0.85, "group": "ship", "panel": "weapons",
        "label": "Collisions",
        "hint": "A heavy thump when your ship hits something."},
    "hit_taken": {"kind": "hit", "gain": 0.90, "group": "ship", "panel": "weapons",
        "label": "Incoming hits",
        "hint": "A thud each time your ship is shot, sized by the damage and harder on the hull."},
    "hit_rumble": {"kind": "level", "gain": 0.25, "group": "ship", "panel": "weapons", "on": False,
        "label": "Hit rumble",
        "hint": "The game's own shake under fire: a short rumble after each hit that builds under heavy fire."},
    "thrust": {"kind": "level", "gain": 0.20, "group": "ship", "panel": "flight",
        "label": "Thrust",
        "hint": "Rumble that follows how hard the engines push."},
    "boost": {"kind": "level", "gain": 0.08, "group": "ship", "panel": "flight",
        "label": "Boost",
        "hint": "A harder rumble on top of the thrust while you boost."},
    "speed": {"kind": "level", "gain": 0.08, "group": "ship", "panel": "flight", "on": False,
        "label": "Speed",
        "hint": "A low hum that rises with speed."},
    "atmosphere": {"kind": "level", "gain": 0.10, "group": "ship", "panel": "flight",
        "label": "Atmosphere",
        "hint": "A rumble that builds with your speed through air."},
    "maneuver": {"kind": "level", "gain": 0.20, "group": "ship", "panel": "flight",
        "label": "Turning",
        "hint": "A tone while the ship rotates quickly: steady, or a 7 Hz flutter."},
    "gforce": {"kind": "level", "gain": 0.30, "group": "ship", "panel": "flight",
        "label": "G-force",
        "hint": "A heavy rumble while hard turns and burns press you into the seat."},
    "idle": {"kind": "level", "gain": 0.18, "group": "ship", "panel": "systems", "on": False,
        "label": "Engine idle",
        "hint": "A low, steady hum while the ship is powered."},
    "quantum": {"kind": "hit", "gain": 0.55, "group": "ship", "panel": "flight",
        "label": "Quantum travel",
        "hint": "The drive winding up as the jump starts, and a thump as you drop out."},
    "quantum_hum": {"kind": "level", "gain": 0.15, "group": "ship", "panel": "flight", "on": False,
        "label": "Quantum hum",
        "hint": "A steady hum for as long as you are in quantum travel."},
    "wormhole": {"kind": "level", "gain": 0.65, "group": "ship", "panel": "flight",
        "label": "Jump points",
        "hint": "The pull as you near a jump point, the moment you enter, and coming out the far side."},
    "wormhole_tunnel": {"kind": "level", "gain": 0.30, "group": "ship", "panel": "flight",
        "label": "Jump tunnel",
        "hint": "The surge inside the jump tunnel, and the buffets as it shoves the ship."},
    "power": {"kind": "hit", "gain": 0.25, "group": "ship", "panel": "systems",
        "label": "Power up and down",
        "hint": "A rising rumble as the ship powers up, a falling one as it shuts down."},
    "gear": {"kind": "hit", "gain": 0.50, "group": "ship", "panel": "systems",
        "label": "Landing gear",
        "hint": "A clunk as the gear starts and as it locks."},
    "touchdown": {"kind": "hit", "gain": 0.50, "group": "ship", "panel": "systems",
        "label": "Touchdown",
        "hint": "A thump as the gear meets the ground, harder the harder you land."},
    "vtol": {"kind": "level", "gain": 0.20, "group": "ship", "panel": "flight",
        "label": "VTOL thrusters",
        "hint": "A motor whir while the engines swing for VTOL, and a clunk as they lock."},
    "turret": {"kind": "level", "gain": 0.15, "group": "ship", "panel": "weapons",
        "label": "Turret turning",
        "hint": "A motor hum that follows how fast you turn a turret."},
    "ship": {"kind": "hit", "gain": 0.35, "group": "ship", "panel": "systems",
        "label": "Seats and flight mode",
        "hint": "A clunk when you take or leave a seat, or switch decoupled mode."},
    "weapon": {"kind": "hit", "gain": 0.35, "group": "foot", "panel": "foot",
        "label": "Your weapons",
        "hint": "A kick for each shot, sized by the recoil."},
    "beam": {"kind": "level", "gain": 0.35, "group": "foot", "panel": "foot",
        "label": "Beam weapons",
        "hint": "A steady rumble while a beam weapon in your hands fires, following its strength."},
    "tractor": {"kind": "level", "gain": 0.15, "group": "foot", "panel": "foot",
        "label": "Tractor beam",
        "hint": "A soft hum while your tractor beam is on."},
    "footstep": {"kind": "hit", "gain": 0.19, "group": "foot", "panel": "foot", "on": False,
        "label": "Footsteps",
        "hint": "A light tap for each step."},
    "landing": {"kind": "hit", "gain": 0.35, "group": "foot", "panel": "foot", "on": False,
        "label": "Jump landings",
        "hint": "A thump when you land after a jump or a fall, harder the further you fell."},
    "eva": {"kind": "level", "gain": 0.15, "group": "foot", "panel": "foot",
        "label": "Suit thrusters",
        "hint": "A soft rumble while your suit's thrusters push."},
    "heartbeat": {"kind": "hit", "gain": 0.22, "group": "foot", "panel": "foot", "on": False,
        "label": "Heartbeat",
        "hint": "Your character's pulse once it climbs past Starts at. Zero plays it always."},
}

# Options that were A/B tested and kept: on or off, set on the control page.
OPTIONS: tuple[str, ...] = ("size_pitch", "g_drop", "steady_maneuver", "rough_thrust", "cut_through")

# Most important first, per section. Used when "hum_cap" limits the hums.
DEFAULT_ORDER: dict[str, list[str]] = {
    "ship": ["shipgun", "missile", "explosion", "impact", "hit_taken", "gforce", "maneuver",
             "thrust", "boost", "vtol", "turret", "hit_rumble", "quantum", "quantum_hum", "wormhole",
             "wormhole_tunnel", "speed", "atmosphere", "idle", "power",
             "gear", "ship", "countermeasure", "touchdown"],
    "foot": [k for k, v in EFFECTS.items() if v["group"] == "foot"],
}


# An effect that was split out of another, and the one it came from. A saved
# file from before the split gives it the old effect's slider and place.
SPLIT_FROM: dict[str, str] = {"quantum_hum": "quantum", "wormhole_tunnel": "wormhole"}


def effect_order(settings: dict[str, Any], group: str) -> list[str]:
    """The saved priority order of a section, complete and without strangers.

    Unknown ids and repeats are dropped; an effect split out of another goes
    right after it; other ids the saved list lacks follow in the default order,
    and any the default order lacks too (a new effect, or a section without
    one) come last, in EFFECTS order. A section with no effects gives an empty
    list.
    """
    saved = (settings.get("order") or {}).get(group)
    members = {k for k, v in EFFECTS.items() if v["group"] == group}
    out: list[str] = []
    for k in saved if isinstance(saved, list) else []:
        if isinstance(k, str) and k in members and k not in out:
            out.append(k)
    if out:
        for new, old in SPLIT_FROM.items():
            if new in members and new not in out and old in out:
                out.insert(out.index(old) + 1, new)
    out += [k for k in DEFAULT_ORDER.get(group, []) if k not in out]
    out += [k for k in EFFECTS if k in members and k not in out]
    return out


DEFAULTS: dict[str, Any] = {
    "device": None,          # output device name; None until the user picks one
    "channels": "both",      # both | left | right
    "master": 0.95,
    "muted": False,
    "check_updates": True,   # look for a newer release once a day
    # The fader positions (the effects above, Overall strength and the two
    # ducking amounts) were tuned on the rig the README lists under Tested
    # with (a Dayton BST-1 under a seat), checked with a phone on the seat.
    # The band and the centre are a starting point: every seat answers
    # differently, and Tune to your seat finds them.
    "band_low": 22.0,        # Hz; every effect is kept inside this band
    "band_high": 70.0,
    "centre": 31.0,          # Hz; effect pitches are centred on this
    "hum_low": 0.0,          # Hz; the steady hums never play below this (0 = band_low)
    "ducking": 0.50,         # how far hits push the continuous rumble down
    "gun_ducking": 0.25,     # ... and your own guns
    "heartbeat_min_bpm": 96.0,
    "tone_level": 0.60,      # strength of the tuning tone and sweep, before master
    "tone_pulsed": False,    # tuning tone as a train of thumps instead of steady
    "size_pitch": True,      # hits, explosions and impacts sound deeper the harder they are
    "g_drop": True,          # pulling G slides the whole rumble down
    "steady_maneuver": True, # a plain tone for turning, without the flutter
    "rough_thrust": True,    # thrust gets an engine-like roughness
    "cut_through": False,    # your own gun kicks step back while you are being hit
    "hum_cap": 0,            # most continuous effects per section; 0 is no limit (a hum under test always plays)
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
        "hit_damage": 0.05,  # damage of a full-strength hit (a light one reads 0.0005, the heaviest seen 0.12)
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
        if "feel_b" in patch:  # a test build's file: its options keep their current values
            patch = {k: v for k, v in patch.items()
                     if k not in OPTIONS and k not in ("hum_cap", "feel_b")}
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
            if "hum_low" in patch:
                d["hum_low"] = _clamp(patch["hum_low"], 0.0, 120.0, d["hum_low"])
            lo = _clamp(patch.get("band_low", d["band_low"]), 10.0, 120.0, d["band_low"])
            hi = _clamp(patch.get("band_high", d["band_high"]), 20.0, 200.0, d["band_high"])
            if hi < lo + 5.0:  # keep a usable band whichever end moved
                if "band_low" in patch and "band_high" not in patch:
                    lo = hi - 5.0
                else:
                    hi = lo + 5.0
            d["band_low"], d["band_high"] = lo, hi

            for name in OPTIONS:
                if name in patch:
                    d[name] = bool(patch[name])

            if "hum_cap" in patch:
                cap = _clamp(patch["hum_cap"], 0, 6, d["hum_cap"])
                d["hum_cap"] = int(round(cap))

            order = patch.get("order")
            if isinstance(order, dict):
                for group, ids in order.items():
                    if group in DEFAULT_ORDER and isinstance(ids, list):
                        d["order"][group] = effect_order({"order": {group: ids}}, group)

            effects = patch.get("effects")
            if isinstance(effects, dict):
                # A whole settings file from before a split: the new effect
                # starts where the one it came from was. A patch from the page
                # names one effect, never all of them.
                for new, old in SPLIT_FROM.items():
                    if new not in effects and set(EFFECTS) - set(SPLIT_FROM) <= set(effects):
                        effects = {**effects, new: effects[old]}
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
