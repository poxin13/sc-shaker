"""Sound card output: device list, and a stream that follows the settings.

One background thread owns the output stream. It opens whichever device the
settings name, reopens it when the choice changes, and keeps retrying if the
device is missing -- so unplugging and replugging a USB DAC recovers by itself.

Devices are matched by name, not index: PortAudio renumbers them whenever the
set of sound cards changes, and the settings file has to survive that.

While no device is open the engine is still stepped at real-time pace and its
output discarded, so the meters and the scope keep working and effects can be
tuned by eye before any hardware is connected.
"""
from __future__ import annotations

import logging
import threading
import time
from typing import Any

import numpy as np
import sounddevice as sd

from .engine import Engine

log = logging.getLogger("shaker.audio")

RETRY_EVERY = 3.0       # s between attempts to open a missing device
IDLE_BLOCK = 0.02       # s; engine step while no device is open


class AudioOutput:
    def __init__(self, engine: Engine, settings: dict[str, Any]) -> None:
        self.engine = engine
        self.s = settings
        self._pa = threading.Lock()       # guards every PortAudio call but the callback
        self._stream: sd.OutputStream | None = None
        self._open_name: str | None = None
        self._next_try = 0.0
        self._rescan = False
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="shaker-audio", daemon=True)

        self.error: str | None = None
        self.sample_rate: float | None = None
        self.out_channels = 0

    # -- device list -----------------------------------------------------

    @staticmethod
    def _wasapi() -> tuple[int | None, int | None]:
        """(host api index, its default output device index) for WASAPI."""
        for i, api in enumerate(sd.query_hostapis()):
            if "WASAPI" in api["name"]:
                return i, api.get("default_output_device")
        return None, None

    def _outputs(self) -> list[tuple[int, dict[str, Any], bool]]:
        api, default = self._wasapi()
        found = []
        for i, dev in enumerate(sd.query_devices()):
            if dev["max_output_channels"] < 1:
                continue
            if api is not None and dev["hostapi"] != api:
                continue  # one entry per sound card rather than one per driver API
            found.append((i, dev, i == default))
        return found

    def devices(self) -> list[dict[str, Any]]:
        with self._pa:
            return [{"name": d["name"], "channels": d["max_output_channels"],
                     "system_default": is_default}
                    for _, d, is_default in self._outputs()]

    def rescan(self) -> None:
        """Ask the audio thread to re-read the system's sound cards."""
        self._rescan = True

    # -- lifecycle -------------------------------------------------------

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._thread.join(timeout=2.0)
        with self._pa:
            self._close()

    def status(self) -> dict[str, Any]:
        return {
            "device": self._open_name,
            "playing": self._stream is not None,
            "error": self.error,
            "sample_rate": self.sample_rate,
            "channels": self.out_channels,
        }

    # -- stream ----------------------------------------------------------

    def _callback(self, outdata, frames, _time, _status) -> None:
        try:
            mono = self.engine.render(frames)
            mode = self.s["channels"]
            outdata.fill(0.0)
            if outdata.shape[1] == 1:
                outdata[:, 0] = mono
            else:
                if mode != "right":
                    outdata[:, 0] = mono
                if mode != "left":
                    outdata[:, 1] = mono
        except Exception:  # never let an exception abort the stream
            outdata.fill(0.0)

    def _close(self) -> None:
        if self._stream is not None:
            try:
                self._stream.close()
            except Exception:
                pass
        self._stream = None
        self._open_name = None

    def _open(self, name: str) -> None:
        match = next(((i, d) for i, d, _ in self._outputs() if d["name"] == name), None)
        if match is None:
            raise RuntimeError(f"“{name}” is not connected")
        index, dev = match
        rate = float(dev["default_samplerate"])
        channels = min(2, int(dev["max_output_channels"]))
        self.engine.set_sample_rate(rate)
        stream = sd.OutputStream(device=index, samplerate=rate, channels=channels,
                                 dtype="float32", latency="low",
                                 callback=self._callback)
        stream.start()
        self._stream, self._open_name = stream, name
        self.sample_rate, self.out_channels = rate, channels
        log.info("playing to %s (%d Hz, %d ch)", name, rate, channels)

    def _reinit(self) -> None:
        """Make PortAudio re-enumerate devices. Only safe with no stream open."""
        try:
            sd._terminate()
            sd._initialize()
        except Exception as e:  # pragma: no cover - depends on the driver
            log.warning("could not rescan sound cards: %s", e)

    def _run(self) -> None:
        # PortAudio was initialised on the importing thread. WASAPI streams have
        # to be opened on the thread that initialised it, or the first open
        # fails, so start it again here, on the thread that owns the stream.
        with self._pa:
            self._reinit()
        while not self._stop.is_set():
            wanted = self.s["device"]
            with self._pa:
                dead = self._stream is not None and not self._stream.active
                if self._rescan or dead or wanted != self._open_name:
                    if self._stream is not None:
                        self._close()
                        self._next_try = 0.0
                    if self._rescan:
                        self._reinit()
                        self._rescan = False
                        self._next_try = 0.0
                    if wanted is None:
                        self.error = None
                    elif time.monotonic() >= self._next_try:
                        try:
                            self._open(wanted)
                            self.error = None
                        except Exception as e:
                            self.error = str(e)
                            self._next_try = time.monotonic() + RETRY_EVERY
                            self._reinit()   # so a replugged device is seen next time
                playing = self._stream is not None
            if playing:
                self._stop.wait(0.25)
            else:
                # Keep the meters alive with no hardware attached.
                self.engine.render(int(self.engine.sr * IDLE_BLOCK))
                self._stop.wait(IDLE_BLOCK)
