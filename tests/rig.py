"""Test rig for the telemetry sink: replay real clips, or hand-built events,
through the real `TelemetrySink` into a fake engine that records what fired."""
from __future__ import annotations

import copy
import gzip
import json
import time
from pathlib import Path

import pytest

from scapi.mapping import map_event
from shaker.settings import DEFAULTS
from shaker.telemetry import TelemetrySink

CLIPS_DIR = Path(__file__).resolve().parent / "data" / "clips"
CLIP_NAMES = sorted(p.name[:-len(".jsonl.gz")] for p in CLIPS_DIR.glob("*.jsonl.gz"))


class FakeEngine:
    """Records every trigger and level call, stamped with the rig clock."""

    def __init__(self, rig: "Rig") -> None:
        self._rig = rig
        self.triggers: list[tuple[float, str, float, str | None]] = []
        self.pitches: list[float | None] = []      # each trigger's `pitch`, in step
        self.levels: dict[str, list[tuple[float, float]]] = {}

    def trigger(self, effect, strength=1.0, variant=None, pitch=None):
        self.triggers.append((self._rig.t, effect, strength, variant))
        self.pitches.append(pitch)

    def set_level(self, effect, level):
        self.levels.setdefault(effect, []).append((self._rig.t, level))

    def fired(self, effect) -> list[tuple[float, float]]:
        return [(t, s) for t, e, s, _ in self.triggers if e == effect]

    def pitched(self, effect) -> list[tuple[float, float | None]]:
        """(strength, pitch) of each trigger of `effect`."""
        return [(s, p) for (_, e, s, _), p in zip(self.triggers, self.pitches) if e == effect]

    def level_at(self, effect, t) -> float:
        level = 0.0
        for at, value in self.levels.get(effect, []):
            if at > t:
                break
            level = value
        return level


class Rig:
    def __init__(self, monkeypatch, settings: dict | None = None) -> None:
        self.t = 0.0
        monkeypatch.setattr(time, "monotonic", lambda: 1000.0 + self.t)
        self.engine = FakeEngine(self)
        self.sink = TelemetrySink(self.engine, settings or copy.deepcopy(DEFAULTS))

    def send(self, props: dict, dt: float = 1 / 60) -> None:
        self.t += dt
        self.sink.update(props)

    def wait(self, seconds: float) -> None:
        self.t += seconds


@pytest.fixture
def rig(monkeypatch):
    return Rig(monkeypatch)


def clip_path(name: str) -> Path:
    return CLIPS_DIR / f"{name}.jsonl.gz"


def load_clip(name: str) -> list[dict]:
    with gzip.open(clip_path(name), "rt", encoding="utf8") as f:
        return [json.loads(line) for line in f if line.strip()]


def replay(name: str, monkeypatch, settings: dict | None = None) -> Rig:
    rig = Rig(monkeypatch, settings)
    for record in load_clip(name):
        rig.t = record["t"]
        rig.sink.update(map_event(record))
    return rig


def _vec(props: dict, name: str, x=0.0, y=0.0, z=0.0) -> None:
    props[f"{name}.x"], props[f"{name}.y"], props[f"{name}.z"] = x, y, z


def ship_frame(demand=0.0, actual=0.0, speed=0.0, turn=0.0, orientation=(0.1, 0.2, 0.3),
               power=1, gear=None, vtol=None) -> dict:
    p: dict = {}
    _vec(p, "sc.vehicle.accel", demand)
    _vec(p, "sc.vehicle.accel_alt", demand)
    _vec(p, "sc.vehicle.angular_velocity", actual)
    _vec(p, "sc.vehicle.velocity", speed)
    _vec(p, "sc.vehicle.vec35", turn)
    _vec(p, "sc.vehicle.orientation", *orientation)
    _vec(p, "sc.vehicle.vec34")
    _vec(p, "sc.vehicle.vec39")
    p["sc.raw.e3.m4"] = power
    if gear is not None:
        p["sc.raw.e3.m92"] = gear
    if vtol is not None:
        p["sc.raw.e3.m42"] = vtol
    return p


def impact(intensity=1.0, vector=6.0) -> dict:
    p: dict = {"sc.impact.count": 1}
    _vec(p, "sc.impact.vector", 0.0, vector, 0.0)
    if intensity is not None:
        p["sc.impact.a"] = intensity
    return p


def actor(off_ground=0, vz=0.0, mode=0, push=0.0, zero_g=0) -> dict:
    p: dict = {"sc.raw.e12.m39": off_ground, "sc.raw.e12.m45": mode, "sc.raw.e12.m40": zero_g}
    _vec(p, "sc.raw.e12.m9", 0.0, 0.0, vz)
    _vec(p, "sc.raw.e12.m42", push, 0.0, 0.0)
    return p


def footstep(down=True, strength=0.8) -> dict:
    return {"sc.actor.footstep.count": 1, "sc.raw.e16.m39": 0 if down else 1,
            "sc.raw.e16.m40": strength}


def hit(shield=0.0, hull=0.0, where=5.0) -> dict:
    """A hit on the ship: the damage the shields took, the hull's running
    total, and where on the ship it landed (metres from its centre)."""
    p: dict = {"sc.hit_taken.count": 1, "sc.raw.e7.m40": shield, "sc.raw.e7.m39": hull}
    _vec(p, "sc.raw.e7.m38", where)
    return p


def gun(size=0.03, kind=0) -> dict:
    """One ship gun's shot (kind 2 is a countermeasure, which reads size 1)."""
    return {"sc.weapon.ship_shot.count": 1, "sc.raw.e5.m104": size, "sc.raw.e5.m171": kind}


def recoil(value=0.0, flag=0) -> dict:
    p: dict = {"sc.weapon.shot_fired": flag}
    _vec(p, "sc.weapon.recoil", 0.0, value, 0.0)
    return p


def turret(rate) -> dict:
    p: dict = {}
    _vec(p, "sc.raw.e11.m38", 0.0, 0.0, rate)
    return p
