"""Wires the pieces together: game server, engine, sound card, recordings.

The game connects each time it sets up D-BOX (at load, and when you enter the
universe), and was not seen coming back within minutes if this process
restarts. So the part that holds that connection (the gRPC service) is kept
apart from the part that changes while effects are being tuned (settings,
engine, telemetry mapping, sound output). `App.reload()` re-imports the second
part and swaps it in under the live connection.
"""
from __future__ import annotations

import importlib
import json
import logging
import os
import pathlib
import threading
import time
from concurrent import futures
from typing import Any, Callable

from . import __version__

import grpc

import scapi.server as scserver
from scapi.mapping import EVENT_NAMES, map_event

from . import audio as audio_mod
from . import character as character_mod
from . import checks as checks_mod
from . import connector as connector_mod
from . import engine as engine_mod
from . import gamecheck as gamecheck_mod
from . import report as report_mod
from . import settings as settings_mod
from . import ship as ship_mod
from . import signals as signals_mod
from . import startup as startup_mod
from . import telemetry as telemetry_mod
from . import updates as updates_mod
from .home import data_dir, install_kind

# In dependency order: each imports names from the ones before it.
RELOADABLE = (settings_mod, engine_mod, signals_mod, ship_mod, character_mod,
              telemetry_mod, audio_mod)

log = logging.getLogger("shaker")


class _Recorder(scserver.Recorder):
    """The upstream recorder, made safe to stop while the game is posting."""

    def write(self, kind: str, payload: dict) -> None:
        try:
            super().write(kind, payload)
        except ValueError:      # file closed between the check and the write
            pass

    def close(self) -> None:
        with self._lock:
            super().close()
            self._fh = None


class _Service(scserver.LiveMotionService):
    """The upstream service, noting when the game last opened its stream (it
    does that each time it sets up D-BOX), for the checklist."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.last_open: float | None = None       # epoch seconds

    def LiveMotionStream(self, request_iterator, context):
        self.last_open = time.time()
        yield from super().LiveMotionStream(request_iterator, context)


class App:
    def __init__(self, root: pathlib.Path | None = None) -> None:
        self.root = root or data_dir()
        self.captures = self.root / "captures"
        self.settings, self.engine, self.sink, self.audio = self._build()
        self.build = 1                 # goes up on every reload; the page watches it
        self._reload_lock = threading.Lock()
        # The sink stands in for upstream's UDP aggregator: same update() call.
        self.service = _Service(_Recorder(None), agg=self.sink)
        self._grpc: grpc.Server | None = None
        self.game_port: int | None = None
        self.game_error: str | None = None
        self.setup_job = connector_mod.SetupJob()
        self.game_watch = gamecheck_mod.GameWatch()
        self.started_wall = time.time()
        self.updates = updates_mod.UpdateChecker(self.root, __version__)
        self._update_state: dict[str, Any] = {"applying": False, "error": None}
        self._update_lock = threading.Lock()
        self._update_stop = threading.Event()
        # Set by whatever keeps the process alive (tray, console loop) so that
        # request_quit can end it; see request_quit().
        self.quit_callback: Callable[[], None] | None = None
        # Test-only: look at a fake connector tree. Setup itself never uses it.
        self._livemotion = pathlib.Path(
            os.environ.get("SC_SHAKER_LIVEMOTION") or connector_mod.LIVEMOTION)

        self._lock = threading.Lock()
        self._recording: pathlib.Path | None = None
        self._replay_stop = threading.Event()
        self._replay_thread: threading.Thread | None = None
        self._replay_file: str | None = None
        self._replay_pos = 0.0
        self._rate_mark = (time.monotonic(), 0)
        self._rate = 0.0

    def _build(self):
        settings = settings_mod.Settings(self.root / "shaker.json")
        engine = engine_mod.Engine(settings.data)
        sink = telemetry_mod.TelemetrySink(engine, settings.data)
        audio = audio_mod.AudioOutput(engine, settings.data)
        return settings, engine, sink, audio

    def reload(self) -> str | None:
        """Load the effect code and settings file again, keeping the game link.

        Covers settings.py, engine.py, signals.py, ship.py, character.py,
        telemetry.py, audio.py and shaker.json.
        Returns None, or what went wrong; on failure the previous code keeps
        running.
        """
        with self._reload_lock:
            try:
                for mod in RELOADABLE:      # catch a typo before touching anything
                    path = pathlib.Path(mod.__file__)
                    compile(path.read_text(encoding="utf8"), str(path), "exec")
                for mod in RELOADABLE:
                    importlib.reload(mod)
                settings, engine, sink, audio = self._build()
            except Exception as e:
                log.exception("reload failed; still running the previous code")
                return f"{type(e).__name__}: {e}"
            self.stop_replay()
            old = self.sink
            self.audio.stop()
            for name in ("events", "last_event", "vehicle", "in_vehicle_until", "heart_rate"):
                if hasattr(old, name) and hasattr(sink, name):
                    setattr(sink, name, getattr(old, name))
            self.settings, self.engine, self.sink, self.audio = settings, engine, sink, audio
            self.service.agg = sink
            audio.start()
            self.build += 1
            log.info("reloaded effects and settings (build %d)", self.build)
            return None

    # -- game-facing server ----------------------------------------------

    def start_game_server(self, port: int, plaintext: bool = False) -> bool:
        """Listen for Star Citizen's D-BOX client. Loopback only."""
        cert = self.root / "certs" / "livemotion.crt"
        key = self.root / "certs" / "livemotion.key"
        server = grpc.server(futures.ThreadPoolExecutor(max_workers=8))
        scserver.pbg.add_LiveMotionServicer_to_server(self.service, server)
        addr = f"127.0.0.1:{port}"
        try:
            if plaintext:
                bound = server.add_insecure_port(addr)
            else:
                if not cert.exists() or not key.exists():
                    self.game_error = ("No certificate: the app could not create "
                                       f"one in {cert.parent}")
                    return False
                bound = server.add_secure_port(
                    addr, scserver.build_credentials(cert, key))
            if not bound:
                raise RuntimeError("bind failed")
        except Exception as e:
            log.error("could not listen on %s: %s", addr, e)
            self.game_error = (f"Another program is using port {port}, the one the game "
                               f"connects to. Most often it is a second copy of SC "
                               f"Shaker. Close it, then quit SC Shaker from its tray "
                               f"icon and start it again.")
            return False
        server.start()
        self._grpc, self.game_port, self.game_error = server, port, None
        log.info("waiting for Star Citizen on %s", addr)
        return True

    def connector_setup(self) -> bool:
        """Start the one-prompt connector setup. False if already running or
        the game server is not listening yet (no port to point the game at)."""
        if self.setup_job.state()["running"] or self.game_port is None:
            return False
        self.setup_job.start(self.game_port, self.root / "certs",
                             self.root / "connector-result.json")
        return True

    def checks(self) -> dict[str, Any]:
        """The setup checklist, plus the state of the connector setup job."""
        connector = connector_mod.status(
            self.game_port, self.root / "certs" / "livemotion.crt", self._livemotion)
        watch = self.game_watch.snapshot()
        channels = watch["channels"]
        channel = next((c for c in channels if c.name == watch["last_dbox_channel"]),
                       channels[0] if channels else None)
        items = checks_mod.evaluate(checks_mod.CheckInputs(
            connector=connector, port=self.game_port, port_error=self.game_error,
            audio=self.audio.status(), connected=self.service._clients > 0,
            game_running=watch["running"], app_started=self.started_wall,
            last_dbox=watch["last_dbox"], last_connect=self.service.last_open,
            channel=channel))
        return {"checks": items, "ok": all(c["state"] != "fail" for c in items),
                "setup": self.setup_job.state(), "update": self.update_info(),
                "startup": startup_mod.is_enabled()}

    # -- updates -------------------------------------------------------------

    def update_info(self) -> dict[str, Any]:
        """The newer release, if any, and whether it can be installed now."""
        kind = install_kind()
        reason = None
        if kind != "installer":
            reason = "Running from a git clone: update with git pull." if kind == "git"                 else "This copy was not installed by the installer, so it cannot update itself."
        elif self.service._clients > 0:
            reason = "Close Star Citizen first, then update."
        elif self._update_state["applying"]:
            reason = "Updating."
        found = self.updates.available
        return {
            "current": __version__,
            "available": {"version": found.version, "notes_url": found.notes_url}
            if found else None,
            "install": kind, "can_apply": reason is None, "reason": reason,
            "applying": self._update_state["applying"],
            "error": self._update_state["error"],
        }

    def start_update(self) -> str | None:
        """Install the available release in the background, then quit so the
        launcher can start it. Returns why not, or None if it was started.
        Two presses at once start one update: the check and the start are
        one step under the lock."""
        with self._update_lock:
            found = self.updates.available
            info = self.update_info()
            if found is None:
                return "no update is available"
            if not info["can_apply"]:
                return info["reason"]
            self._update_state.update(applying=True, error=None)
        threading.Thread(target=self._apply_update, args=(found,),
                         name="shaker-update", daemon=True).start()
        return None

    def _apply_update(self, release: updates_mod.Release) -> None:
        try:
            updates_mod.apply_update(release, self.root.parent)
        except Exception as e:
            log.exception("update to %s failed", release.version)
            self._update_state.update(applying=False,
                                      error=updates_mod.failure_message(e))
            return
        log.info("updated to %s; restarting", release.version)
        self.request_quit()

    def _watch_updates(self) -> None:
        while not self._update_stop.is_set():
            try:
                self.updates.maybe_check(bool(self.settings.data.get("check_updates", True)))
            except Exception:
                log.exception("update check failed")
            self._update_stop.wait(6 * 3600.0)

    def request_quit(self) -> None:
        """Stop the app and end the process's main loop (tray or console)."""
        self.stop()
        callback = self.quit_callback
        if callback is not None:
            callback()

    def report(self) -> str:
        """A scrubbed Markdown report for a bug report."""
        return report_mod.build_report(report_mod.collect_facts(self))

    def start(self) -> None:
        self.audio.start()
        threading.Thread(target=self._watch_updates, name="shaker-updates",
                         daemon=True).start()

    def stop(self) -> None:
        self._update_stop.set()
        self.stop_replay()
        self.record(False)
        if self._grpc is not None:
            self._grpc.stop(grace=0.5)
        self.audio.stop()

    # -- recordings ------------------------------------------------------

    def record(self, on: bool) -> None:
        with self._lock:
            if on and self._recording is None:
                path = self.captures / time.strftime("session-%Y%m%d-%H%M%S.jsonl")
                self.service.rec = _Recorder(path)
                self._recording = path
            elif not on and self._recording is not None:
                old, self.service.rec = self.service.rec, _Recorder(None)
                old.close()
                self._recording = None

    def recordings(self) -> list[dict[str, Any]]:
        """The 30 newest recordings, with their size and when each was last
        written (epoch seconds): the page shows a recording's length as that
        less the start time in its name."""
        if not self.captures.is_dir():
            return []
        files = sorted(((p, p.stat()) for p in self.captures.glob("*.jsonl")),
                       key=lambda f: f[1].st_mtime, reverse=True)
        return [{"name": p.name, "bytes": st.st_size, "modified": round(st.st_mtime, 1)}
                for p, st in files[:30]]

    def delete_recording(self, name: str) -> str | None:
        """Delete one recording from captures/. Returns why not, or None."""
        path = self.captures / pathlib.Path(name).name   # no directory traversal
        if path.suffix != ".jsonl" or not path.is_file():
            return "no such recording"
        with self._lock:
            if self._recording == path:
                return "it is still recording; stop the recording first"
        if self._replay_file == path.name:
            self.stop_replay()                # Windows will not delete an open file
        try:
            path.unlink()
        except OSError as e:
            return str(e)
        log.info("deleted recording %s", path.name)
        return None

    def start_replay(self, name: str) -> bool:
        path = self.captures / pathlib.Path(name).name   # no directory traversal
        if not path.is_file():
            return False
        self.stop_replay()
        self._replay_stop.clear()
        self._replay_file = path.name
        self._replay_pos = 0.0
        self._replay_thread = threading.Thread(
            target=self._replay, args=(path,), name="shaker-replay", daemon=True)
        self._replay_thread.start()
        return True

    def stop_replay(self) -> None:
        t = self._replay_thread
        if t is not None:
            self._replay_stop.set()
            t.join(timeout=1.5)
        self._replay_thread = None
        self._replay_file = None

    def _replay(self, path: pathlib.Path) -> None:
        """Feed a recorded session through the sink at its original pace."""
        first = None
        began = time.monotonic()
        try:
            with path.open(encoding="utf8") as fh:
                for line in fh:
                    if self._replay_stop.is_set():
                        break
                    try:
                        rec = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    if not str(rec.get("kind", "")).startswith("post_event"):
                        continue
                    stamp = rec.get("t") or 0.0
                    if first is None:
                        first = stamp
                    self._replay_pos = stamp - first
                    wait = self._replay_pos - (time.monotonic() - began)
                    if wait > 0 and self._replay_stop.wait(min(wait, 5.0)):
                        break
                    self.sink.update(map_event(rec))
        except OSError as e:
            log.warning("replay stopped: %s", e)
        self.engine.silence()
        self._replay_file = None

    # -- state for the UI --------------------------------------------------

    def state(self) -> dict[str, Any]:
        now = time.monotonic()
        t0, n0 = self._rate_mark
        if now - t0 >= 0.5:
            self._rate = (self.sink.events - n0) / (now - t0)
            self._rate_mark = (now, self.sink.events)

        game = self.sink.status()
        game.update({
            "connected": self.service._clients > 0,
            "rate": round(self._rate),
            "port": self.game_port,
            "error": self.game_error,
        })
        audio = self.audio.status()
        audio.update({
            "peak": round(self.engine.peak, 3),
            "limiting": now - self.engine.limited_at < 0.4,
        })
        rec = self._recording
        return {
            "build": self.build,
            "settings": self.settings.snapshot(),
            "game": game,
            "audio": audio,
            "activity": {k: round(v, 3) for k, v in self.engine.activity.items()},
            "recording": {
                "on": rec is not None,
                "file": rec.name if rec else None,
                "bytes": rec.stat().st_size if rec and rec.exists() else 0,
            },
            "replay": {"file": self._replay_file, "position": round(self._replay_pos, 1)},
            "recordings": self.recordings(),
            "sweep": {"hz": None if self.engine.sweep_hz is None
                      else round(self.engine.sweep_hz, 1)},
            "tuning": {
                "hz": None if self.engine.sweep_hz is None else round(self.engine.sweep_hz, 1),
                "mode": self.engine.tuning_mode,
                "timed_out": self.engine.tone_timed_out,
            },
            "seen": [
                {"key": row["eventKey"],
                 "name": EVENT_NAMES.get(row["eventKey"], ""),
                 "posted": row["posted"]}
                for row in self.service.registry.summary() if row["posted"]
            ],
        }

    def meta(self) -> list[dict[str, Any]]:
        have = self.settings.data["effects"]
        return [{"id": k, "label": v["label"], "hint": v["hint"], "kind": v["kind"],
                 "group": v["group"], "panel": v["panel"]}
                for k, v in settings_mod.EFFECTS.items() if k in have]
