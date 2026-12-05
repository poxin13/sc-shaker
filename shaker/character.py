"""The on-foot effects: footsteps, landings and the heartbeat."""
from __future__ import annotations

from typing import Any

from .engine import Engine
from .signals import mag, unit

LAND_MIN = 1.5  # m/s of downward speed below which a touchdown is silent
EVA_CURVE = 0.6  # eases the suit-thruster rumble up, so light thrust still reads


def _num(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError, OverflowError):
        return None


class CharacterEffects:
    def __init__(self, engine: Engine, settings: dict[str, Any]) -> None:
        self.engine = engine
        self.s = settings
        self.heart_rate: float | None = None
        self._air = 0  # the last "off the ground" value seen

    def update(self, props: dict[str, Any], now: float, seated: bool) -> None:
        eng = self.engine

        if props.get("sc.actor.footstep.count"):
            # The game reports each step twice: foot down (m39 = 0), then the
            # push-off (m39 = 1). Only the foot-down taps, sized by m40.
            phase = _num(props.get("sc.raw.e16.m39"))
            if phase is None or phase == 0:
                size = _num(props.get("sc.raw.e16.m40"))
                eng.trigger("footstep", 1.0 if size is None else max(0.15, size))

        if "sc.raw.e12.m39" in props:
            self._landing(props, seated)

        if "sc.raw.e12.m45" in props or "sc.raw.e12.m42.x" in props:
            self._eva(props)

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
                eng.trigger("heartbeat", 0.4 + 0.6 * unit(bpm - floor, 60.0))

    def _landing(self, props: dict[str, Any], seated: bool) -> None:
        if seated:
            self._air = 0
            return
        try:
            air = int(props["sc.raw.e12.m39"])
        except (TypeError, ValueError, OverflowError):
            return
        if self._air == 1 and air == 0:
            vz = _num(props.get("sc.raw.e12.m9.z"))
            speed = max(0.0, -vz) if vz is not None else 0.0
            if speed >= LAND_MIN:
                ref = float(self.s["reference"]["landing"])
                self.engine.trigger("landing", 0.25 + 0.75 * unit(speed, ref, dead=LAND_MIN))
        self._air = air

    def _eva(self, props: dict[str, Any]) -> None:
        """The suit thrusters' rumble: only in EVA (mode 2), sized by the push."""
        try:
            push = mag(props, "sc.raw.e12.m42") or 0.0
        except (TypeError, ValueError, OverflowError):
            push = 0.0
        if push != push:  # NaN
            push = 0.0
        level = 0.0
        if _num(props.get("sc.raw.e12.m45")) == 2.0:
            ref = float(self.s["reference"]["eva_thrust"])
            level = unit(push, ref, dead=0.5, curve=EVA_CURVE)
        self.engine.set_level("eva", level)
