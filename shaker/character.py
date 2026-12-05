"""The on-foot effects: footsteps and the heartbeat."""
from __future__ import annotations

from typing import Any

from .engine import Engine
from .signals import unit


class CharacterEffects:
    def __init__(self, engine: Engine, settings: dict[str, Any]) -> None:
        self.engine = engine
        self.s = settings
        self.heart_rate: float | None = None

    def update(self, props: dict[str, Any], now: float, seated: bool) -> None:
        eng = self.engine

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
                eng.trigger("heartbeat", 0.4 + 0.6 * unit(bpm - floor, 60.0))
