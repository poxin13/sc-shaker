"""Every handler survives partial or odd events. Telemetry runs on the gRPC
worker thread, where an exception would end the game's whole D-BOX stream, not
just the event. `TelemetrySink.update` catches and logs one as a last resort;
these tests also check that nothing is logged, so that guard cannot hide a bug
in a handler."""
import logging

import pytest

from rig import ship_frame


def errors(caplog) -> list[logging.LogRecord]:
    return [r for r in caplog.records if r.levelno >= logging.ERROR]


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
    ship_frame(gear="x"),
    {"sc.raw.e0.m93": "x"},
    {"sc.raw.e4.m54": "x"},
    {"sc.actor.heart_rate": "x"},
])
def test_partial_events_never_raise(rig, props, caplog):
    rig.send(props)
    rig.send(props)
    assert errors(caplog) == []


def test_a_handler_that_raises_is_logged_not_passed_on(rig, monkeypatch, caplog):
    def broken(props, now):
        raise RuntimeError("broken handler")

    class Forward:
        def __init__(self):
            self.got = []

        def update(self, props):
            self.got.append(props)

    monkeypatch.setattr(rig.sink.ship, "update", broken)
    rig.sink.forward = Forward()
    rig.send(ship_frame())                  # must not raise
    rig.send(ship_frame())
    assert len(errors(caplog)) == 1         # once a minute at most
    assert "broken handler" in caplog.text  # with the traceback
    assert len(rig.sink.forward.got) == 2   # the events still went on
    rig.wait(61.0)
    rig.send(ship_frame())
    assert len(errors(caplog)) == 2
