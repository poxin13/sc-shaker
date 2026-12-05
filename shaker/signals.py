"""Small helpers shared by the effect modules for reading telemetry."""
from __future__ import annotations

import math
from typing import Any

VECTOR_ENDS = (".x", ".y", ".z")


def num(value: Any) -> float | None:
    """A property as a float, or None if it is absent or not a number."""
    try:
        return float(value)
    except (TypeError, ValueError, OverflowError):
        return None


def mag(props: dict[str, Any], base: str) -> float | None:
    """Length of an x/y/z vector property, or None if it is not in this event
    (or cannot be measured)."""
    x = props.get(base + ".x")
    if x is None:
        return None
    y = props.get(base + ".y") or 0.0
    z = props.get(base + ".z") or 0.0
    try:
        return math.sqrt(x * x + y * y + z * z)
    except (TypeError, ValueError, OverflowError):
        return None  # a non-numeric or absurd component counts as no vector


def unit(value: float, full: float, dead: float = 0.0, curve: float = 1.0) -> float:
    """Scale `value` to 0..1 against a full-strength reference."""
    if full <= dead:
        return 0.0
    u = (value - dead) / (full - dead)
    return 0.0 if u <= 0.0 else min(1.0, u) ** curve
