"""Every handler survives partial or odd events: telemetry runs on the gRPC
worker thread, where an exception loses the event."""
import pytest


@pytest.mark.parametrize("props", [
    {"sc.impact.count": 1}, {"sc.hit_taken.count": 1}, {"sc.raw.e3.m42": 0.5},
    {"sc.raw.e11.m38.x": 0.3}, {"sc.raw.e12.m39": 0}, {"sc.raw.e12.m39": 1},
    {"sc.raw.e12.m45": 2}, {"sc.actor.footstep.count": 1}, {"sc.raw.e16.m40": 0.5},
    {"sc.vehicle.accel.x": 1.0},
    {"sc.impact.count": 1, "sc.impact.a": "loud"},
    {"sc.raw.e12.m39": float("inf")},
    {"sc.raw.e12.m39": "x"},
    {"sc.raw.e12.m45": 2, "sc.raw.e12.m42.x": 10**400},
    {"sc.actor.footstep.count": 1, "sc.raw.e16.m39": "x", "sc.raw.e16.m40": "x"},
    {"sc.hit_taken.count": 1, "sc.raw.e7.m38.x": "x"},
    {"sc.raw.e11.m38.x": "x"},
    {"sc.raw.e3.m42": "x"},
])
def test_partial_events_never_raise(rig, props):
    rig.send(props)
    rig.send(props)
