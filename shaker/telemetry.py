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
    sc.raw.e0.m93           the game's frame time, s
    sc.vehicle.accel_alt    the same thrust demand as accel, but zero once the
                            ship stands on its gear, where accel freezes
"""
from __future__ import annotations

import collections
import math
import time
from typing import Any

from scapi import mapping

from .engine import Engine

mapping.PULSE_EVENTS.update({5: "sc.weapon.ship_shot", 6: "sc.weapon.missile"})
mapping.EVENT_NAMES.update({5: "ship_gun_shot", 6: "missile_launch"})

SHOT_GAP = 0.020         # s; shortest time between two weapon kicks (an
                         # Arrow's fast guns fire every 28 ms)
JOLT_GAP = 0.6           # s; one thump per collision, however long it scrapes
JOLT_GROW = 0.1          # s; a hit may still build for this long after it starts
JOLT_MAX_SPEED = 2000.0  # m/s; above any normal flight, so quantum travel is ignored
DEMAND_WINDOW = 0.3      # s; the ship answers a thrust change within a few frames
GEAR_TICK = 0.11         # s between motor ticks while the gear travels
GEAR_MAX = 12.0          # s; no gear takes longer than this


def _mag(props: dict[str, Any], base: str) -> float | None:
    """Length of an x/y/z vector property, or None if it is not in this event."""
    x = props.get(base + ".x")
    if x is None:
        return None
    y = props.get(base + ".y") or 0.0
    z = props.get(base + ".z") or 0.0
    return math.sqrt(x * x + y * y + z * z)


def _unit(value: float, full: float, dead: float = 0.0, curve: float = 1.0) -> float:
    """Scale `value` to 0..1 against a full-strength reference."""
    if full <= dead:
        return 0.0
    u = (value - dead) / (full - dead)
    return 0.0 if u <= 0.0 else min(1.0, u) ** curve


class TelemetrySink:
    def __init__(self, engine: Engine, settings: dict[str, Any]) -> None:
        self.engine = engine
        self.s = settings
        self.forward = None            # optional second consumer (UDP aggregator)

        self.events = 0                # total events received
        self.last_event = 0.0          # monotonic time of the most recent one
        self.vehicle: str | None = None
        self.in_vehicle_until = 0.0
        self.heart_rate: float | None = None

        self._recoil = 0.0
        self._last_shot = 0.0
        self._last_jolt = 0.0
        self._jolt = 0.0               # strength already played for this hit
        self._speed = 0.0
        self._frame = 1.0 / 60.0       # s; the game's frame time
        self._demands: collections.deque[tuple[float, float]] = collections.deque()
        self._gear: float | None = None
        self._gear_moving = False
        self._gear_since = 0.0
        self._gear_tick = 0.0
        self._decoupled: Any = None

    # Called from the gRPC worker thread, once per posted event.
    def update(self, props: dict[str, Any]) -> None:
        if not props:
            return
        now = time.monotonic()
        self.events += 1
        self.last_event = now
        ref = self.s["reference"]
        eng = self.engine

        frame = props.get("sc.raw.e0.m93")
        if frame is not None and 0.002 < frame < 0.1:
            self._frame = float(frame)

        # ---- ship motion (vehicle frame, once per game frame while seated) ----
        demand = _mag(props, "sc.vehicle.accel")
        if demand is not None:
            self.in_vehicle_until = now + 1.0
            # accel_alt is the same thrust demand, except that it reads zero
            # once the ship is standing on its gear, where accel freezes at
            # its last value. The dead zone hides the thrust that only holds
            # a hovering ship up against gravity (5.5 m/s^2).
            thrust = _mag(props, "sc.vehicle.accel_alt")
            if thrust is None:
                thrust = demand
            eng.set_level("thrust", _unit(thrust, ref["accel"], dead=7.0, curve=0.7))
            self._demands.append((now, thrust))
            while now - self._demands[0][0] > DEMAND_WINDOW:
                self._demands.popleft()
        speed = _mag(props, "sc.vehicle.velocity")
        if speed is not None:
            self._speed = speed
            eng.set_level("speed", _unit(speed, ref["speed"], curve=1.5))
        turn = _mag(props, "sc.vehicle.vec35")
        if turn is not None:
            eng.set_level("maneuver", _unit(turn, ref["turn_rate"], dead=0.1))

        # A collision: more acceleration than the thrusters were asking for.
        # Its size is the speed the ship lost in that frame, so a scrape, a
        # hard landing and a wreck come out as different strengths.
        actual = _mag(props, "sc.vehicle.angular_velocity")
        if actual is not None and self._demands and self._speed < JOLT_MAX_SPEED:
            asked = max(d for _, d in self._demands)
            if actual > 1.25 * asked + ref["bump"]:
                lost = actual * self._frame                      # m/s
                strength = 0.25 + 0.75 * _unit(math.log10(max(lost, 2.0) / 2.0),
                                               math.log10(ref["wreck"] / 2.0))
                if now - self._last_jolt > JOLT_GAP:
                    self._last_jolt, self._jolt = now, strength
                    eng.trigger("impact", strength)
                elif now - self._last_jolt < JOLT_GROW and strength > self._jolt:
                    # The same hit, still building over the next frame or two.
                    eng.trigger("impact", strength - self._jolt)
                    self._jolt = strength

        # ---- landing gear: 0 up, 0.5 travelling, 1 down and locked ----
        gear = props.get("sc.raw.e3.m92")
        if gear is not None:
            moving = 0.01 < gear < 0.99
            if self._gear is not None and gear != self._gear:
                if moving and not self._gear_moving:
                    self._gear_since = now
                    eng.trigger("gear", 0.7)                     # doors unlatch
                elif not moving:
                    eng.trigger("gear", 1.0)                     # locked
            # The motor, as a run of soft ticks while the gear travels. Capped
            # in case some ship parks this value half way.
            if (moving and self._gear is not None and now - self._gear_since < GEAR_MAX
                    and now - self._gear_tick > GEAR_TICK):
                self._gear_tick = now
                eng.trigger("gear", 0.22)
            self._gear, self._gear_moving = gear, moving

        name = props.get("sc.vehicle.name")
        if isinstance(name, str) and name:
            self.vehicle = name

        # ---- weapons ----
        # The ship frame arrives only while seated, which is what tells a ship
        # gun from a hand-held one: both drive the same recoil stream.
        seated = now < self.in_vehicle_until

        # Ship guns post one event per shot per gun. Guns firing together land
        # within a few milliseconds of each other and count as one kick.
        if props.get("sc.weapon.ship_shot.count") and now - self._last_shot > SHOT_GAP:
            eng.trigger("shipgun" if seated else "weapon", 0.75)
            self._last_shot = now
        if props.get("sc.weapon.missile.count"):
            eng.trigger("missile", 1.0)

        # Hand-held weapons: the game flags the first shot of a burst, then
        # streams the recoil decay every frame. A fresh jump in that envelope
        # is the next shot, so automatic fire still gets one kick per round.
        # Ignored while seated, where the per-shot event above covers it.
        recoil = _mag(props, "sc.weapon.recoil")
        if recoil is not None:
            full = ref["recoil"]
            flagged = bool(props.get("sc.weapon.shot_fired"))
            jumped = recoil > self._recoil * 1.25 + 0.15 * full
            if not seated and (flagged or jumped) and now - self._last_shot > SHOT_GAP:
                eng.trigger("weapon", max(0.35, _unit(recoil, full)))
                self._last_shot = now
            self._recoil = recoil

        # ---- discrete events ----
        if props.get("sc.impact.count"):
            force = _mag(props, "sc.impact.vector")
            eng.trigger("impact", 1.0 if force is None
                        else max(0.3, _unit(force, ref["impact"])))

        if props.get("sc.actor.footstep.count"):
            eng.trigger("footstep", 1.0)

        rate = props.get("sc.actor.heart_rate")
        if rate is None:
            rate = props.get("sc.actor.heartbeat_bpm")
        if rate:
            self.heart_rate = float(rate)
        if props.get("sc.actor.heartbeat.count"):
            floor = float(self.s["heartbeat_min_bpm"])
            bpm = self.heart_rate
            if bpm is None or floor <= 0.0:
                eng.trigger("heartbeat", 0.7)
            elif bpm >= floor:
                eng.trigger("heartbeat", 0.4 + 0.6 * _unit(bpm - floor, 60.0))

        if props.get("sc.vehicle.transition.count"):
            eng.trigger("ship", 1.0)
        decoupled = props.get("sc.vehicle.decoupled")
        if decoupled is not None:
            if self._decoupled is not None and decoupled != self._decoupled:
                eng.trigger("ship", 0.6)
            self._decoupled = decoupled

        if self.forward is not None:
            self.forward.update(props)

    def status(self) -> dict[str, Any]:
        now = time.monotonic()
        return {
            "events": self.events,
            "receiving": self.last_event > 0 and now - self.last_event < 2.0,
            "in_vehicle": now < self.in_vehicle_until,
            "vehicle": self.vehicle,
            "heart_rate": self.heart_rate,
        }
