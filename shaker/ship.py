"""The ship effects: thrust, speed, maneuver, G-force, engine idle, quantum
travel, jump points, collisions, explosions, hits taken, power, landing gear,
VTOL, turret turning, the seat transition and decoupling."""
from __future__ import annotations

import collections
import math
from typing import Any

from .engine import Engine, hums
from .signals import VECTOR_ENDS, mag, num, unit

JOLT_GAP = 0.6           # s; one thump per collision, however long it scrapes
JOLT_GROW = 0.1          # s; a hit may still build for this long after it starts
BOOM_GAP = 0.5           # s; the events of one explosion play as one boom
BOOM_GROW = 0.25         # s; a stronger event this soon adds to the boom
HIT_GAP = 0.07           # s; hits closer than this play as one thud
HULL_BONUS = 1.25        # a hit on the hull lands this much harder than on shields
HULL_UNKNOWN = 0.6       # a hull hit whose size cannot be told yet (see _hit)
HULL_MEMORY = 120.0      # s a hull part's running total is remembered
CRASH_LINK = 0.15        # s; an event 8 this soon after a collision is part of it
SPIKE_FRAMES = 3         # a collision is over within this many frames; a push
                         # that lasts longer is something else
SPIKE_WAIT = 0.08        # s; if the ship frames stop mid-spike, play it anyway
BOOST_THRUST = 20.0      # m/s^2 the engines must push before a boost is felt: the
                         # flag also blips as the gear starts moving on a planet
ATMOSPHERE_FULL = 0.9    # the game's atmosphere rumble at full strength (0.26 flying
                         # fast low down, 0.88 at the height of a re-entry)
TOUCH_MIN = 20.0         # m/s^2 of jolt, in one frame, for a touchdown (39 and 63 recorded)
TOUCH_FULL = 90.0        # ... and for a full-strength one
TOUCH_SPEED = 20.0       # m/s; faster than this it is no landing
TOUCH_GAP = 0.5          # s; a bounce is part of the same touchdown
WORM_HOLD = 1.0          # s the jump point still counts after its last shake
WORM_GAP = 0.6           # s between buffets in the tunnel
WORM_MAX = 0.6           # the strongest a buffet gets; the pull at the mouth
                         # of the jump point would otherwise be a wall of them
QT_FRAMES = 12           # identical ship frames in a row: quantum travel
DEMAND_WINDOW = 0.3      # s; the ship answers a thrust change within a few frames
SEAT_GAP = 1.0           # s without a ship frame: the pilot left the seat
GEAR_TICK = 0.11         # s between motor ticks while the gear travels
GEAR_MAX = 12.0          # s; no gear takes longer than this
VTOL_MAX = 12.0          # s; no VTOL swing takes longer than this
GFORCE_TAU = 0.3         # s; how slowly the G-force rumble follows the acceleration
VTOL_STILL = 0.25        # s; a value that has not moved this long is parked

# The game's jump point shakes, and how much of each to play: the gate (the
# approach and exit, then the moment of entry) on Jump points, the tunnel on
# Jump tunnel. The gate is turned down a little against the tunnel.
_GATE_FIELDS = (("sc.raw.e4.m54", 0.7), ("sc.raw.e4.m55", 0.8))
_TUNNEL_FIELDS = (("sc.raw.e4.m56", 1.0),)


def _shake(props: dict, fields: tuple) -> float | None:
    """The strongest of `fields`, weighted; None if the frame has none of them."""
    out = None
    for key, weight in fields:
        value = num(props.get(key))
        if value is not None:
            out = max(out or 0.0, weight * value)
    return out


class ShipEffects:
    def __init__(self, engine: Engine, settings: dict[str, Any]) -> None:
        self.engine = engine
        self.s = settings

        self._last_jolt = 0.0
        self._jolt = 0.0               # strength already played for this hit
        self._last_boom = -1e9
        self._boom = 0.0               # strength already played for this explosion
        self._boom_pending = 0.0       # an event 8 a collision spike took in
        self._last_hit = -1e9
        self._hit_strength = 0.0       # strength already played for this thud
        self._hull: list[tuple[float, float]] = []   # running hull totals seen, and when
        self._over = 0                 # frames in a row pushed past the thrust
        self._spike = 0.0              # the strongest of them
        self._spike_at = 0.0
        self._sudden = False           # it began in a single frame
        self._g = 0.0                  # smoothed acceleration, for the G-force rumble
        self._actual = 0.0             # the ship's acceleration, last frame
        self._worm_until = 0.0         # in or at a jump point until then
        self._last_worm = 0.0
        self._boost = False            # the game's boost flag
        self._prev_actual: float | None = None   # the ship's acceleration, one frame back
        self._touch_at = -1e9          # the last touchdown
        self._speed_was = 0.0          # the ship's speed one frame back, before any jolt
        self._worm_buffet = "wormhole" # who a buffet belongs to: the gate or "wormhole_tunnel"
        self._qt = False               # in quantum travel
        self._qt_frame: tuple | None = None
        self._qt_same = 0
        self._speed = 0.0
        self._frame = 1.0 / 60.0       # s; the game's frame time
        self._demands: collections.deque[tuple[float, float]] = collections.deque()
        self._gear: float | None = None
        self._gear_moving = False
        self._gear_since = 0.0
        self._gear_tick = 0.0
        self._power: bool | None = None
        self._vtol: float | None = None
        self._vtol_left = 0.0
        self._vtol_changed = 0.0
        self._last_frame = 0.0         # when the last ship frame arrived
        self._decoupled: Any = None

    def update(self, props: dict[str, Any], now: float) -> None:
        ref = self.s["reference"]
        eng = self.engine

        if "sc.vehicle.accel.x" in props:
            if now - self._last_frame > SEAT_GAP:
                # A different seat, maybe a different ship: what the last one
                # was doing says nothing about this one. An explosion the
                # last spike took in still plays.
                self._release_boom(now)
                self._power = self._gear = self._vtol = None
                self._gear_moving = False
                self._over = self._qt_same = 0
                self._g = 0.0
                self._qt, self._qt_frame = False, None
            self._last_frame = now
        elif self._over and now - self._spike_at > SPIKE_WAIT:
            # The ship frames stopped in the middle of a spike: the crash that
            # ends the flight still gets its thump.
            if self._over <= SPIKE_FRAMES and self._sudden:
                self.jolted(now)
                # A crash that ends the flight leaves nothing to hum.
                for k in hums("ship"):
                    eng.set_level(k, 0.0)
            self._release_boom(now)
            self._over = 0

        frame = num(props.get("sc.raw.e0.m93"))
        if frame is not None and 0.002 < frame < 0.1:
            self._frame = frame

        # ---- ship motion (vehicle frame, once per game frame while seated) ----
        demand = mag(props, "sc.vehicle.accel")
        speed = mag(props, "sc.vehicle.velocity")
        if demand is not None:
            # Quantum travel: the frame is frozen, down to the last bit. An
            # all-zero frame is an Arena Commander spawn, not a jump.
            vectors = tuple(v for k, v in props.items()
                            if k.startswith("sc.vehicle.") and k.endswith(VECTOR_ENDS))
            if vectors == self._qt_frame and speed == 0.0 and any(vectors):
                self._qt_same += 1
            else:
                self._qt_frame, self._qt_same = vectors, 0
            qt = self._qt_same >= QT_FRAMES
            if qt != self._qt:
                self._qt = qt
                eng.trigger("quantum", 1.0, variant=None if qt else "exit")
            if qt:
                eng.set_level("quantum_hum", 1.0)
            # accel_alt is the same thrust demand, except that it reads zero
            # once the ship is standing on its gear, where accel freezes at
            # its last value. The dead zone hides the thrust that only holds
            # a hovering ship up against gravity (5.5 m/s^2).
            thrust = mag(props, "sc.vehicle.accel_alt")
            if thrust is None:
                thrust = demand
            if self._qt:
                thrust = 0.0           # frozen at whatever it read as the jump began
            eng.set_level("thrust", unit(thrust, ref["accel"], dead=7.0, curve=0.7))
            eng.set_level("boost", 1.0 if self._boost and thrust >= BOOST_THRUST else 0.0)
            self._demands.append((now, thrust))
            while now - self._demands[0][0] > DEMAND_WINDOW:
                self._demands.popleft()
        if speed is not None:
            self._speed_was, self._speed = self._speed, speed
            eng.set_level("speed", unit(speed, ref["speed"], curve=1.5))
        turn = mag(props, "sc.vehicle.vec35")
        if turn is not None:
            eng.set_level("maneuver", unit(turn, ref["turn_rate"], dead=0.1))

        # A collision: more acceleration than the thrusters were asking for,
        # arriving all at once and gone again within a frame or three. Its
        # size is the speed the ship lost in a frame, so a scrape, a hard
        # landing and a wreck come out as different strengths. It plays as the
        # spike ends, about 15 ms late, because a push that goes on is not a
        # collision: that is hard braking, or a jump point, where it becomes
        # the tunnel's buffeting instead.
        actual = mag(props, "sc.vehicle.angular_velocity")
        if actual is not None:
            # A touchdown: with the gear down and the ship moving slowly, the
            # ground stops it within a frame, so it jolts and loses most of
            # its speed at once (lifting off jolts too, but gains speed). Far
            # gentler than a collision, and played in its place when a landing
            # is hard enough for both.
            jolt = actual - self._prev_actual if self._prev_actual is not None else 0.0
            self._prev_actual = actual
            if (jolt >= TOUCH_MIN and self._gear is not None and self._gear >= 0.99
                    and 0.2 < self._speed_was < TOUCH_SPEED and self._speed <= 0.6 * self._speed_was
                    and now - self._touch_at > TOUCH_GAP):
                self._touch_at = now
                eng.trigger("touchdown", max(0.3, unit(jolt, TOUCH_FULL)))
        if actual is not None and self._demands:
            asked = max(d for _, d in self._demands)
            before, self._actual = self._actual, actual
            if actual > 1.25 * asked + ref["bump"]:
                lost = actual * self._frame                      # m/s
                strength = 0.25 + 0.75 * unit(math.log10(max(lost, 2.0) / 2.0),
                                              math.log10(ref["wreck"] / 2.0))
                if not self._over:
                    self._sudden = actual > 2.0 * before + 0.5 * ref["bump"]
                self._over += 1
                self._spike = max(self._spike, strength) if self._over > 1 else strength
                self._spike_at = now
                if self._over > SPIKE_FRAMES:
                    self._release_boom(now)              # too long for a collision
                if (self._over > SPIKE_FRAMES and now < self._worm_until
                        and now - self._last_worm > WORM_GAP):
                    self._last_worm = now
                    eng.trigger(self._worm_buffet, min(WORM_MAX, strength))
            elif self._over:
                # A frame of exact zeros is the quantum drive taking hold, which
                # throws one wild frame of its own on the way in.
                if (self._over <= SPIKE_FRAMES and self._sudden
                        and not (actual == 0.0 and self._speed == 0.0)):
                    self.jolted(now)
                self._release_boom(now)
                self._over = 0

        # ---- G-force: the acceleration, smoothed, and squared so it builds
        # with the G. A possible collision is skipped, and a very long push
        # is clamped, so neither sticks; so is a value that is not a number,
        # which would stick for good. ----
        if actual is not None:
            if math.isfinite(actual) and not 0 < self._over <= SPIKE_FRAMES:
                sample = min(actual, 4.0 * ref["gforce"])
                self._g += (sample - self._g) * (1.0 - math.exp(-self._frame / GFORCE_TAU))
            if self._qt:
                self._g = 0.0
            eng.set_level("gforce", unit(self._g, ref["gforce"], dead=30.0, curve=2.0))

        # ---- the game's own vibration channels (event 4), each 0..1 ----
        # Boost is a flag; it is played with the thrust frame above. The hit
        # rumble is a short shake after each hit that stacks up under fire.
        # The atmosphere rumble builds with speed through air.
        boost = num(props.get("sc.raw.e4.m41"))
        if boost is not None:
            self._boost = boost > 0.5
            if not self._boost:
                eng.set_level("boost", 0.0)
        rumble = num(props.get("sc.raw.e4.m53"))
        if rumble is not None:
            eng.set_level("hit_rumble", min(1.0, max(0.0, rumble)))
        air = num(props.get("sc.raw.e4.m43"))
        if air is not None:
            eng.set_level("atmosphere", unit(air, ATMOSPHERE_FULL))

        # ---- jump point: the game's own shake, 0..1 ----
        gate, tunnel = _shake(props, _GATE_FIELDS), _shake(props, _TUNNEL_FIELDS)
        if gate is not None or tunnel is not None:
            if max(gate or 0.0, tunnel or 0.0) > 0.02:
                self._worm_until = now + WORM_HOLD
                self._worm_buffet = "wormhole_tunnel" if (tunnel or 0.0) >= (gate or 0.0) else "wormhole"
        if gate is not None:
            eng.set_level("wormhole", gate)
        if tunnel is not None:
            eng.set_level("wormhole_tunnel", tunnel)

        # ---- ship power: 0 off, 1 on ----
        power = props.get("sc.raw.e3.m4")
        if power is not None:
            on = bool(power)
            if self._power is not None and on != self._power:
                eng.trigger("power", 1.0, variant=None if on else "off")
            self._power = on
        if demand is not None:
            eng.set_level("idle", 1.0 if self._power and not self._qt else 0.0)

        # ---- landing gear: 0 up, 0.5 travelling, 1 down and locked ----
        gear = num(props.get("sc.raw.e3.m92"))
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

        # ---- VTOL: 0 and 1 are the two ends, in between the engines swing ----
        vtol = num(props.get("sc.raw.e3.m42"))
        if vtol is not None:
            moving = 0.01 < vtol < 0.99
            was = self._vtol is not None and 0.01 < self._vtol < 0.99
            if moving and not was:
                self._vtol_left = now
            # The first value after a seat change is not a change: a VTOL
            # parked half way would otherwise whir for a moment.
            if self._vtol is not None and vtol != self._vtol:
                self._vtol_changed = now
            if was and not moving:
                eng.trigger("vtol", 1.0)                         # locked
            whir = (moving and now - self._vtol_changed <= VTOL_STILL
                    and now - self._vtol_left < VTOL_MAX)
            eng.set_level("vtol", 1.0 if whir else 0.0)
            self._vtol = vtol

        # ---- turret: the turn rate, while seated in one ----
        rate = mag(props, "sc.raw.e11.m38")
        if rate is not None:
            eng.set_level("turret", unit(rate, ref["turret_rate"], dead=0.05))

        # ---- discrete events ----
        if props.get("sc.impact.count"):
            force = mag(props, "sc.impact.vector")
            level = num(props.get("sc.impact.a"))   # None: size it from the vector
            if level is not None:
                strength = max(0.3, level)
            elif force is None:
                strength = 1.0
            else:
                strength = max(0.3, unit(force, ref["impact"]))
            if 0 < self._over <= SPIKE_FRAMES and self._sudden:
                # What may be a collision is under way: the event belongs to
                # it. If the spike turns out to be something else, the event
                # plays as an explosion after all (_release_boom).
                self._spike = max(self._spike, strength)
                self._boom_pending = max(self._boom_pending, strength)
            elif self._last_jolt and now - self._last_jolt <= CRASH_LINK:
                if strength > self._jolt:
                    eng.trigger("impact", strength - self._jolt, pitch=strength)
                    self._jolt = strength
            else:
                self.exploded(strength, now)

        if props.get("sc.hit_taken.count"):
            strength, pitch = self._hit(props, ref, now)
            if now - self._last_hit >= HIT_GAP:
                self._last_hit, self._hit_strength = now, strength
                eng.trigger("hit_taken", strength, pitch=pitch)
            elif strength > self._hit_strength:
                # A stronger hit right behind a weaker one adds to its thud.
                eng.trigger("hit_taken", strength - self._hit_strength, pitch=pitch or strength)
                self._hit_strength = strength

        if props.get("sc.vehicle.transition.count"):
            eng.trigger("ship", 1.0)
        decoupled = props.get("sc.vehicle.decoupled")
        if decoupled is not None:
            if self._decoupled is not None and decoupled != self._decoupled:
                eng.trigger("ship", 0.6)
            self._decoupled = decoupled

    def exploded(self, strength: float, now: float) -> None:
        """Play an explosion (event 8): one boom for the 2 or 3 events each
        explosion sends, topped up by a stronger one that follows soon."""
        if now - self._last_boom > BOOM_GAP:
            self._last_boom, self._boom = now, strength
            self.engine.trigger("explosion", strength)
        elif now - self._last_boom < BOOM_GROW and strength > self._boom:
            # A top-up sounds as deep as the boom it adds to (switch size_pitch).
            self.engine.trigger("explosion", strength - self._boom, pitch=strength)
            self._boom = strength

    def _release_boom(self, now: float) -> None:
        """The spike that took in an event 8 was not a collision after all
        (too long, or the quantum drive's frame, or it was dropped): the event
        plays as the explosion it is."""
        if self._boom_pending:
            strength, self._boom_pending = self._boom_pending, 0.0
            self.exploded(strength, now)

    def _hit(self, props: dict[str, Any], ref: dict[str, float], now: float) -> tuple[float, float | None]:
        """Strength and pitch of a hit on the ship, from its damage.

        The game sends the damage the shields took (m40) for each hit. For the
        hull it sends a running total (m39) that only ever rises, one total
        per part hit, so a hull hit's size is what it added to the nearest
        total below it; the first hit on a part has nothing to compare with.
        A hull hit lands harder and at the deepest pitch. Where the hit
        landed (m38, metres from the ship's centre) plays no part.
        """
        shield, hull = num(props.get("sc.raw.e7.m40")), num(props.get("sc.raw.e7.m39"))
        if shield is None and hull is None:
            return 1.0, None

        def size(damage: float) -> float:
            return max(0.25, unit(damage, ref["hit_damage"], curve=0.4))

        if hull:
            self._hull = [(v, t) for v, t in self._hull if now - t < HULL_MEMORY]
            below = [v for v, _ in self._hull if v <= hull]
            if below:
                last = max(below)
                self._hull = [(v, t) for v, t in self._hull if v != last]
                base = size(hull - last)
            else:
                base = HULL_UNKNOWN
            self._hull.append((hull, now))
            return min(1.0, HULL_BONUS * base), 1.0
        return size(shield or 0.0), None

    def jolted(self, now: float) -> None:
        """Play the collision whose spike has just ended, with any event 8 it
        took in."""
        self._boom_pending = 0.0
        if now - self._touch_at <= TOUCH_GAP:
            return                     # a landing on the gear: Touchdown has played it
        strength = self._spike
        if now - self._last_jolt > JOLT_GAP:
            self._last_jolt, self._jolt = now, strength
            self.engine.trigger("impact", strength)
        elif now - self._last_jolt < JOLT_GROW and strength > self._jolt:
            # The same hit, still building over the next frame or two.
            self.engine.trigger("impact", strength - self._jolt, pitch=strength)
            self._jolt = strength
