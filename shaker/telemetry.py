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
"""
from __future__ import annotations

import time
from typing import Any

from scapi import mapping

from .character import CharacterEffects
from .engine import Engine
from .ship import ShipEffects
from .signals import mag, unit

mapping.PULSE_EVENTS.update({5: "sc.weapon.ship_shot", 6: "sc.weapon.missile",
                             7: "sc.hit_taken"})
mapping.EVENT_NAMES.update({5: "ship_gun_shot", 6: "missile_launch",
                            7: "hit_taken", 11: "turret"})

SHOT_GAP = 0.020         # s; shortest time between two weapon kicks (an
                         # Arrow's fast guns fire every 28 ms)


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

    @property
    def heart_rate(self) -> float | None:
        return self.character.heart_rate

    @heart_rate.setter
    def heart_rate(self, value: float | None) -> None:
        self.character.heart_rate = value

    # Called from the gRPC worker thread, once per posted event.
    def update(self, props: dict[str, Any]) -> None:
        if not props:
            return
        now = time.monotonic()
        self.events += 1
        self.last_event = now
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
        recoil = mag(props, "sc.weapon.recoil")
        if recoil is not None:
            full = ref["recoil"]
            flagged = bool(props.get("sc.weapon.shot_fired"))
            jumped = recoil > self._recoil * 1.25 + 0.15 * full
            if not seated and (flagged or jumped) and now - self._last_shot > SHOT_GAP:
                eng.trigger("weapon", max(0.35, unit(recoil, full)))
                self._last_shot = now
            self._recoil = recoil

        self.character.update(props, now, seated)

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
