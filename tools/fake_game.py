"""A stand-in for Star Citizen, for testing the shaker without the game.

Connects to the LiveMotion server exactly as the game's D-BOX client does
(TLS, same RPCs), registers events using the layouts the real game was observed
to use, and plays a short scripted session at the game's ~48 Hz:

     0 s  on foot: footsteps, a calm heartbeat, a burst from a hand-held weapon
     5 s  take a seat in a parked ship, power up, lift off, raise the gear
     8 s  accelerate, turn
    11 s  fire the ship's guns, then a missile
    14 s  toggle decoupled
    15 s  fly through a jump point
    18 s  a short quantum jump
    21 s  crash into something
    23 s  leave the ship, heart racing
    27 s  done

The values are modelled on recordings of the real game (upstream's README
"Observed behaviour", and the notes at the top of shaker/telemetry.py); this
proves the chain works, not that the real game behaves the same way.

Usage:
    python tools/fake_game.py                 # TLS to 127.0.0.1:51666
    python tools/fake_game.py --speed 4       # four times faster
"""
from __future__ import annotations

import argparse
import math
import pathlib
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scapi"))

import grpc  # noqa: E402

import LiveMotion_pb2 as pb  # noqa: E402
import LiveMotion_pb2_grpc as pbg  # noqa: E402

I32, F32, STR, XYZ = 23, 25, 96, 137      # FieldDefinition.type, as observed
HZ = 48.0

# eventKey -> [(type, meaning)], as the real game registers them (the fields
# the shaker reads; the game sends more)
SCHEMAS = {
    0:  [(F32, 93)],                                              # frame time
    1:  [(STR, 30)],                                              # vehicle identity
    2:  [],                                                       # enter/leave
    3:  [(XYZ, 68), (XYZ, 38), (XYZ, 40), (XYZ, 9), (XYZ, 35),   # vehicle frame:
         (F32, 92), (I32, 4)],                                    # ... gear, power
    4:  [(F32, 54), (F32, 55), (F32, 56)],                        # jump point shake
    5:  [(F32, 104), (I32, 171)],                                 # ship gun shot
    6:  [(I32, 104), (I32, 171)],                                 # missile launch
    9:  [(I32, 38)],                                              # decoupled
    12: [(F32, 47)],                                              # actor state
    13: [(XYZ, 38), (XYZ, 39), (XYZ, 40), (XYZ, 41), (I32, 42)],  # weapon recoil
    14: [(F32, 38)],                                              # heartbeat
    16: [(F32, 38)],                                              # footstep
}
RECOIL = (-0.0520, -0.0634, -0.0549, -0.0328, -0.0153, -0.0085)   # one shot, y


def field(kind: int, value) -> pb.EventField:
    if kind == I32:
        return pb.EventField(dataInt32=int(value))
    if kind == F32:
        return pb.EventField(dataFloat32=float(value))
    if kind == STR:
        return pb.EventField(dataString=str(value))
    x, y, z = value
    return pb.EventField(dataFloat32XYZ=pb.XYZ_StructFloat32(x=x, y=y, z=z))


def timeline() -> list[tuple[float, int, list]]:
    """(time, eventKey, values) for the whole scripted session, sorted."""
    ev: list[tuple[float, int, list]] = []
    zero = (0.0, 0.0, 0.0)

    def beats(start: float, end: float, bpm: float) -> None:
        t = start
        while t < end:
            ev.append((t, 12, [bpm]))
            ev.append((t, 14, [bpm]))
            t += 60.0 / bpm

    # on foot
    t = 0.3
    while t < 4.8:
        ev.append((t, 16, [1.0]))
        t += 0.45
    beats(0.0, 5.0, 62.0)
    # a hand-held burst: eight shots, 150 ms apart; only the first is flagged
    for shot in range(8):
        for i, y in enumerate(RECOIL):
            t = 2.0 + shot * 0.15 + i / HZ
            v = (0.0, y, y * 0.2)
            ev.append((t, 13, [v, zero, zero, zero, 1 if shot == 0 and i == 0 else 0]))

    # in the ship
    ev.append((5.0, 1, ["ANVL_Arrow"]))
    ev.append((5.0, 2, []))
    n = int((23.0 - 5.0) * HZ)
    speed = 0.0
    for i in range(n):
        t = 5.0 + i / HZ
        s = t - 5.0
        # thrust the pilot asks for; the ship follows it until it hits something
        burn = 40.0 if 0.5 < s < 1.5 else (110.0 if 3.0 < s < 5.5 else 0.0)
        speed = min(260.0, speed + burn / HZ)
        hit = abs(s - 16.5) < 0.5 / HZ                      # the crash, one frame
        actual = (0.0, -9000.0, 0.0) if hit else (0.0, burn, 0.0)
        if hit:
            speed = 0.0
        # a jump point: the game's own shake, and a pull the thrusters never
        # asked for; first the approach, then the entry, then the tunnel
        j = s - 10.0
        jump = 0.0 <= j < 2.6
        if jump:
            actual = (0.0, 280.0 + 120.0 * math.sin(j * 5.0), 0.0)
        ev.append((t, 4, [0.5 if 0.0 <= j < 0.5 else 0.0,
                          0.75 if 0.5 <= j < 0.8 else 0.0,
                          0.6 + 0.4 * math.sin(j * 3.0) if 0.8 <= j < 2.6 else 0.0]))
        quantum = 13.0 <= s < 15.5                          # the frame freezes
        # the real game never reports a ship as perfectly still, except then
        drift = 2.8e-4 * math.sin(i * 0.7)
        spin = 1.2 * math.sin((s - 5.5) * 2.0) if 5.5 < s < 8.5 else 0.0
        gear = 1.0 if s < 1.0 else (0.5 if s < 3.0 else 0.0)
        standing = s < 0.5                                  # on its gear: no thrust
        asked = zero if standing else (0.0, burn, 5.3)
        ev.append((t, 0, [1.0 / HZ]))
        ev.append((t, 3, [asked, asked, zero if quantum else actual,
                          zero if quantum else (drift, speed, 0.0),
                          (spin, spin * 0.3, 0.0), gear,
                          0 if s < 0.25 else 1]))           # powers up once seated
    # the ship's guns: eight shots, 100 ms apart, two guns firing together
    for shot in range(8):
        for _gun in range(2):
            ev.append((11.0 + shot * 0.1, 5, [0.073, 0]))
    ev.append((13.0, 6, [2, 0]))                            # a missile
    ev.append((14.0, 9, [1]))
    ev.append((14.6, 9, [0]))

    # out again, shaken
    ev.append((23.0, 2, []))
    beats(23.2, 27.0, 128.0)
    t = 23.4
    while t < 27.0:
        ev.append((t, 16, [1.0]))
        t += 0.33
    ev.sort(key=lambda e: e[0])
    return ev


def requests(speed: float):
    ci = pb.ClientInfo(client_id="sc-shaker-fake-game", client_type=pb.LiveMotionGame)
    rid = 0

    def env(**kw):
        nonlocal rid
        rid += 1
        return pb.LiveMotionRequest(client_info=ci, request_id=rid,
                                    timestamp=int(time.time() * 1e6), **kw)

    yield env(initialize=pb.InitializeParam(
        appKey="StarCitizen", appVersion=1, apiKey="LiveMotionApiMD.fake"))
    yield env(open=pb.OpenParam())
    for key, fields in SCHEMAS.items():
        yield env(register_event=pb.RegisterEventParam(
            eventDefinition=pb.EventDefinition(
                eventKey=key, eventMeaning=key, fieldCount=len(fields),
                fieldDef=[pb.FieldDefinition(type=t, meaning=m, offset=i * 16)
                          for i, (t, m) in enumerate(fields)])))
    yield env(start=pb.StartParam())

    began = time.monotonic()
    for when, key, values in timeline():
        wait = when / speed - (time.monotonic() - began)
        if wait > 0:
            time.sleep(wait)
        kinds = [t for t, _ in SCHEMAS[key]]
        yield env(post_event=pb.PostEventParam(eventInfo=pb.EventInfo(
            eventKey=key, count=1,
            eventData=[pb.EventData(eventField=[
                field(k, v) for k, v in zip(kinds, values)])])))

    yield env(stop=pb.StopParam())
    yield env(close=pb.CloseParam())
    yield env(terminate=pb.TerminateParam())


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--target", default="127.0.0.1:51666")
    ap.add_argument("--plaintext", action="store_true")
    ap.add_argument("--cert", type=pathlib.Path, default=ROOT / "certs" / "livemotion.crt")
    ap.add_argument("--speed", type=float, default=1.0)
    args = ap.parse_args(argv)

    if args.plaintext:
        ch = grpc.insecure_channel(args.target)
    else:
        creds = grpc.ssl_channel_credentials(root_certificates=args.cert.read_bytes())
        ch = grpc.secure_channel(
            args.target, creds,
            options=(("grpc.ssl_target_name_override", "LiveMotionComm"),))
    with ch:
        try:
            grpc.channel_ready_future(ch).result(timeout=8)
        except grpc.FutureTimeoutError:
            print(f"cannot connect to {args.target}; is the shaker app running?",
                  file=sys.stderr)
            return 1
        stub = pbg.LiveMotionStub(ch)
        replies = bad = 0
        for resp in stub.LiveMotionStream(requests(max(0.1, args.speed))):
            replies += 1
            bad += resp.result_code != 0
        print(f"session played: {replies} replies from the server, {bad} errors")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
