"""sc-shaker -- drive a single bass shaker from Star Citizen's haptic telemetry.

Sits on top of `scapi`: the game connects to the LiveMotion shim server, the
mapped telemetry is handed to an effect engine in-process, and the engine
synthesises low-frequency audio for one sound card output.

    Star Citizen --(gRPC/TLS)--> scapi --> shaker.telemetry --> shaker.engine --> sound card

Run it with `python -m shaker`.
"""
from __future__ import annotations

__version__ = "0.3.0.1"
