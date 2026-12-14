"""Turn mapped Star Citizen telemetry into engine levels and triggers.

`TelemetrySink.update()` has the same shape as `scapi.publish.Aggregator.update`,
so it is handed to `scapi.server.LiveMotionService` in the aggregator's place
and receives every event's mapped properties in-process, at the game's full
~48 Hz, with no UDP hop and no upstream file changed.

Property names come from `scapi/mapping.py`. Several of them are inferred from
a single recorded session rather than confirmed, so the scaling constants live
in the settings file ("reference") instead of being buried here.

Upstream's names for the ship frame do not all hold up. A recording in an
ANVL_Arrow (2026-12-03: guns, a missile, a fatal crash) shows:

    sc.vehicle.accel             thrust the ship is asking for, m/s^2. Stays at
                                 full while the ship sits at its speed limit.
    sc.vehicle.angular_velocity  not rotation: the acceleration the ship actually
                                 has, m/s^2. Zero at rest, equal to the thrust
                                 while speeding up, and 37,000 in the frame of
                                 the crash against a normal ceiling of 195.
    sc.vehicle.vec35             the real rotation rate, rad/s (up to 1.6).
    sc.vehicle.velocity          m/s. `sc.vehicle.speed` read 1/130 of it.

The same recording identified two events upstream leaves unnamed. They are
added to its tables below at import time, so no upstream file has to change:

    event 5   one per shot per ship gun
    event 6   one per missile launched

The game sent no impact event (8) for that crash, so a collision is also taken
from the spike in the ship's actual acceleration.

A second recording the same day (gear out while hovering, then a 13 m/s landing)
added three more:

    sc.raw.e3.m92           landing gear: 0 up, 0.5 travelling (3.3 s), 1 locked
    sc.raw.e3.m4            ship power: 0 off, 1 on (a third recording, in an
                            ORIG_m80, power cycled while parked)
    sc.raw.e0.m93           the game's frame time, s
    sc.vehicle.accel_alt    the same thrust demand as accel, but zero once the
                            ship stands on its gear, where accel freezes

A fourth, in the m80 (a jump point transit, then a 189 s quantum jump), gave:

    sc.raw.e4.m54           the game's own shake for a jump point, 0..1: the
                            approach (0.2 waiting at the gate) and the exit
    sc.raw.e4.m55           the same for the moment of entry
    sc.raw.e4.m56           the same for the tunnel, rising and falling with
                            the turbulence
    sc.raw.e4.m41           1 while boosting (not used here)

Quantum travel has no event and no field of its own. What gives it away is
that the ship frame stops changing: for the whole jump every vector in it is
bit-for-bit the frame before, with the velocity exactly zero. Nothing else in
four recordings does that; even a ship at rest drifts in the last decimals.

That recording also showed what a collision is not. Braking hard from
1,400 m/s, the pull into the jump point and the tunnel's turbulence all push
the ship harder than its thrusters asked, for 12 frames or more at a time. The
three real collisions on record each lasted one frame.

Recordings of 2026-12-04 and 05, in Arena Commander (ship, on-foot tests in the
style of Star Marine, and an ANVL Asgard turret), identified more:

    event 7   a hit on your ship. Vector m38 is the strength (2 to 19), m42 and
              m43 the direction (yaw, pitch). Arrives in bursts of up to about
              10 a second. Mapped here as sc.hit_taken.count.
    event 8   m39 (sc.impact.a) is the game's own intensity for an explosion,
              0.4 to 1.0. Event 8 arrives 2 or 3 times within 0.2 s for each
              explosion. Upstream saw it with a crash too.
    event 11  turret turn rate: vector m38, rad/s (0.45 slow, 1.4 fast). Sent
              every frame, but only while in a turret.
    e3 m42    VTOL position, 0 to 1, taking 3.2 s each way.
    e12       m39 is 1 while off the ground, m40 is 1 in zero-g, m45 is 2 in
              EVA (0 walking), m9 is the character's velocity (z is vertical,
              and is the landing speed), m42 is the suit thruster push (3.5
              thrusting, 8 to 17 braking), m47 is the heart rate.
    e16       footsteps: m38 is which foot, m39 is 0 for foot down and 1 for the
              push-off 0.07 s later, m40 is the step strength.

An Arena Commander spawn freezes the ship frame with every vector exactly zero.
A real quantum freeze keeps non-zero vectors, so an all-zero freeze is not
quantum travel.

The game sends nothing for fall damage, and nothing for G-force or engine idle;
both are derived here.
"""
from __future__ import annotations

import logging
import time
from typing import Any

from scapi import mapping

from .character import CharacterEffects
from .engine import Engine
from .ship import ShipEffects
from .signals import mag, num, unit

mapping.PULSE_EVENTS.update({5: "sc.weapon.ship_shot", 6: "sc.weapon.missile",
                             7: "sc.hit_taken"})
mapping.EVENT_NAMES.update({5: "ship_gun_shot", 6: "missile_launch",
                            7: "hit_taken", 11: "turret"})

SHOT_GAP = 0.020         # s; shortest time between two weapon kicks (an
                         # Arrow's fast guns fire every 28 ms)
CM_GAP = 0.03            # s; a launch posts its event twice at once: one thump (a
                         # burst of launches comes about 0.1 s apart)
TURRET_QUIET = 2.0       # s without a per-shot event before a turret's shot flag kicks
OWN_GRACE = 0.03         # s after your shot flag was up that a ship shot is still yours
SAME_FRAME = 0.012       # s; a shot arrives up to 8 ms before the flag of its own frame
STREAM_ALIVE = 0.2       # s; with no recoil stream this recent there is no flag to go by
SHOT_RISE = 0.07         # a rise of this share of full recoil, after a fall, is a shot
BEAM_FRAMES = 4          # frames the shot flag must be up for a beam
BEAM_QUIET = 0.3         # s without a shot, flag still up, before it counts as a beam
SUSTAINED = 0.5          # a rise from above this share of the last peak is a beam's
                         # ripple, not a shot (a gun's recoil falls away between shots)
BEAM_WEAPON = 0.04       # a beam whose reading has passed this is a weapon's (0.05 to
                         # 0.07 recorded), not the tractor beam's (0.032 at most)
BEAM_FULL = 0.07         # reading of a beam weapon at full strength
TRACTOR_FULL = 0.03      # recoil reading of a beam at full strength (a tractor
                         # beam reads about 0.03 as it grabs, 0.015-0.02 holding)

LOG_EVERY = 60.0         # s; an event that keeps failing is logged once a minute

COUNTERMEASURE = 2       # event 5's kind for a decoy or noise launch (guns read 0 or 1)
TURRET = 2               # event 10's role while operating a turret
GUN_PLAIN = 0.75         # a ship gun's kick when the game sends no size

log = logging.getLogger("shaker")


def gun_strength(size: float | None) -> float:
    """How hard a ship gun kicks, from the size the game sends with each shot:
    a fighter's guns read about 0.03 (0.75, the kick they always had), a
    heavy turret 0.125 (full strength)."""
    if size is None:
        return GUN_PLAIN
    return min(1.0, max(0.5, 0.67 + 2.63 * size))


class TelemetrySink:
    def __init__(self, engine: Engine, settings: dict[str, Any]) -> None:
        self.engine = engine
        self.s = settings
        self.forward = None            # optional second consumer (UDP aggregator)

        self.events = 0                # total events received
        self.last_event = 0.0          # monotonic time of the most recent one
        self.vehicle: str | None = None
        self.in_vehicle_until = 0.0

        self.ship = ShipEffects(engine, settings)
        self.character = CharacterEffects(engine, settings)

        self._recoil = 0.0
        self._last_shot = 0.0
        self._shot_strength = 0.0      # strength already played for this kick
        self._last_gun = -1e9          # the last per-shot event from a ship gun
        self._last_cm = -1e9           # the last countermeasure launch
        self._role = None              # 0 on foot, 1 pilot, 2 operating a turret, 3 seated
        self._flag_at = -1e9           # the last frame your shot flag was up
        self._recoil_at = -1e9         # the last frame of the recoil stream
        self._waiting = None           # a ship shot (strength, time) waiting for its frame's flag
        self._falling = True           # the recoil reading was not rising, last frame
        self._peak = 0.0               # the highest recoil reading since the last shot began
        self._top = 0.0                # the highest recoil reading since the flag went up
        self._ripple = False           # a beam's ripple was seen since the last shot
        self._held = 0                 # frames in a row with the shot flag up
        self._beam = None              # the beam that is on: "tractor", "beam" or None
        self._log_after = 0.0          # no failure is logged again before this

    @property
    def heart_rate(self) -> float | None:
        return self.character.heart_rate

    @heart_rate.setter
    def heart_rate(self, value: float | None) -> None:
        self.character.heart_rate = value

    # Called from the gRPC worker thread, once per posted event. Upstream's
    # stream catches nothing but gRPC errors, so an exception from here would
    # end the game's whole D-BOX stream: a failing event is logged and skipped.
    def update(self, props: dict[str, Any]) -> None:
        if not props:
            return
        now = time.monotonic()
        self.events += 1
        self.last_event = now
        try:
            self._play(props, now)
        except Exception:
            if now >= self._log_after:
                self._log_after = now + LOG_EVERY
                log.exception("skipped a telemetry event with %s", list(props))

        if self.forward is not None:
            self.forward.update(props)

    def _play(self, props: dict[str, Any], now: float) -> None:
        ref = self.s["reference"]
        eng = self.engine

        if "sc.vehicle.accel.x" in props:
            self.in_vehicle_until = now + 1.0
        self.ship.update(props, now)

        name = props.get("sc.vehicle.name")
        if isinstance(name, str) and name:
            self.vehicle = name

        # ---- weapons ----
        # The ship frame arrives only while seated, which is what tells a ship
        # gun from a hand-held one: both drive the same recoil stream.
        seated = now < self.in_vehicle_until

        role = num(props.get("sc.raw.e10.m38"))
        if role is not None:
            self._role = role

        # Ship guns post one event per shot per gun, with the gun's size; a
        # countermeasure posts the same event, marked as kind 2. Guns firing
        # together land within a few milliseconds of each other and count as
        # one kick, as strong as the biggest of them.
        # Every gun on the ship posts it, whoever fires: point defence and
        # other turrets too, even while you walk around inside. What marks a
        # shot as yours is your own shot flag (in the recoil stream), which is
        # up for as long as you fire. On foot the event is never yours: a gun
        # in your hands posts only the recoil stream.
        if props.get("sc.weapon.ship_shot.count"):
            if num(props.get("sc.raw.e5.m171")) == COUNTERMEASURE:
                if now - self._last_cm > CM_GAP:
                    eng.trigger("countermeasure", 1.0)
                    self._last_cm = now
            elif seated:
                strength = gun_strength(num(props.get("sc.raw.e5.m104")))
                if now - self._flag_at <= OWN_GRACE or now - self._recoil_at > STREAM_ALIVE:
                    self._gun_kick(strength, now)
                else:
                    self._waiting = (strength, now)    # yours if this frame's flag is up
        if props.get("sc.weapon.missile.count"):
            eng.trigger("missile", 1.0)

        # Hand-held weapons: the game raises the shot flag while you fire and
        # streams the recoil every frame, a pulse for each shot. A rise after
        # the recoil was falling is a shot, so automatic fire gets one kick
        # per round whether the flag stays up through the burst or not.
        # A beam holds the flag up too, with no pulses: a flag held with no
        # shot for BEAM_QUIET is a beam, a hum that follows its reading. A
        # beam weapon reads high, with a ripple that never falls away (a rise
        # from most of the way up is that ripple, not a shot); the tractor
        # beam reads low. Each has a slider of its own.
        # Ignored while seated, where the per-shot event above covers it.
        recoil = mag(props, "sc.weapon.recoil")
        if recoil is not None:
            full = ref["recoil"]
            flagged = bool(props.get("sc.weapon.shot_fired"))
            self._held = self._held + 1 if flagged else 0
            self._recoil_at = now
            if flagged:
                self._flag_at = now
                if self._waiting and now - self._waiting[1] <= SAME_FRAME:
                    self._gun_kick(self._waiting[0], now)
            self._waiting = None
            rise = recoil - self._recoil
            turned = self._falling and rise >= SHOT_RISE * full
            shot = self._held == 1 or (turned and self._recoil <= SUSTAINED * self._peak)
            self._ripple = flagged and not shot and (self._ripple or turned)
            if turned or self._held == 1:
                self._peak = recoil
            self._peak = max(self._peak, recoil)
            self._top = recoil if self._held <= 1 else max(self._top, recoil)
            self._falling = rise < 0.25 * SHOT_RISE * full     # flat counts: not clearly rising
            if not seated and shot and now - self._last_shot > SHOT_GAP:
                strength = max(0.35, unit(recoil, full))
                eng.trigger("weapon", strength)
                self._last_shot = now
            elif (seated and self._role == TURRET and self._held == 1
                  and now - self._last_gun > TURRET_QUIET and now - self._last_shot > SHOT_GAP):
                # A remote turret station posts no per-shot event: its shots
                # show only as this flag. A manned turret posts both, and the
                # per-shot event (with the gun's size) is the one that plays.
                eng.trigger("shipgun", GUN_PLAIN)
                self._last_shot, self._shot_strength = now, GUN_PLAIN
            weapon_beam = self._top >= BEAM_WEAPON
            beam = (not seated and self._held >= BEAM_FRAMES
                    and (now - self._last_shot > BEAM_QUIET or (self._ripple and weapon_beam)))
            kind = None if not beam else "beam" if weapon_beam else "tractor"
            if self._beam and self._beam != kind:
                eng.set_level(self._beam, 0.0)
            if kind == "beam":
                eng.set_level("beam", unit(recoil, BEAM_FULL))
            elif kind == "tractor":
                eng.set_level("tractor", max(0.3, unit(recoil, TRACTOR_FULL)))
            self._beam = kind
            self._recoil = recoil

        self.character.update(props, now, seated)

    def _gun_kick(self, strength: float, now: float) -> None:
        """One of your ship's guns fired: a kick, or a top-up of the kick a
        smaller gun began a moment ago."""
        self._last_gun = now
        if now - self._last_shot > SHOT_GAP:
            self.engine.trigger("shipgun", strength)
            self._last_shot, self._shot_strength = now, strength
        elif strength > self._shot_strength:
            self.engine.trigger("shipgun", strength - self._shot_strength)
            self._shot_strength = strength

    def status(self) -> dict[str, Any]:
        now = time.monotonic()
        return {
            "events": self.events,
            "receiving": self.last_event > 0 and now - self.last_event < 2.0,
            "in_vehicle": now < self.in_vehicle_until,
            "vehicle": self.vehicle,
            "heart_rate": self.heart_rate,
        }
