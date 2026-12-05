"""The control page and its small JSON API, on the standard library only.

Endpoints:
    GET  /                 the page
    GET  /api/state        settings + live status, polled by the page
    GET  /api/scope        the last second of output, for the trace
    GET  /api/devices      sound card outputs
    GET  /api/checks       the setup checklist and connector setup progress
    GET  /api/report       {"text": ...} a Markdown report for a bug report
    GET  /api/feel         the A/B feel switches: id, label, hint
    POST /api/settings     partial settings to merge
    POST /api/test         {"effect": id}        play one effect
    POST /api/record       {"on": bool}          record what the game sends
    POST /api/replay       {"file": name|null}   replay a recording, or stop
    POST /api/recordings/delete {"file": name}   delete a recording
    POST /api/sweep        {"on": bool}          play the frequency sweep
    POST /api/tone         {"hz": number|null}   play or move the tuning tone, or stop
    POST /api/rescan                              re-read the sound cards
    POST /api/connector/setup                     patch the D-BOX connector, behind
                                                  one Windows prompt (starts a job)
    POST /api/update/check                      look for a newer release now
    POST /api/update/apply                      install it and restart
    POST /api/startup {"on": bool}              start with Windows, or not
    POST /api/quit                              stop the app and end the process
    POST /api/reload                            load effect code and settings
                                                  again, keeping the game link

It binds to loopback unless told otherwise. A page on some other site could
still try to POST here from the user's browser, so requests must carry a JSON
content type (which forces a CORS preflight this server never answers) and,
when bound to loopback, a loopback Host header (which defeats DNS rebinding).
"""
from __future__ import annotations

import json
import logging
import pathlib
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

from . import startup as startup_mod
from .app import App

log = logging.getLogger("shaker.web")
STATIC = pathlib.Path(__file__).resolve().parent / "static"
LOOPBACK = ("127.0.0.1", "localhost", "[::1]")


def make_handler(app: App, loopback_only: bool):
    class Handler(BaseHTTPRequestHandler):
        server_version = "sc-shaker"
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt: str, *args: Any) -> None:  # keep the console quiet
            pass

        # -- helpers -----------------------------------------------------

        def _host_ok(self) -> bool:
            if not loopback_only:
                return True
            host = (self.headers.get("Host") or "").rsplit(":", 1)[0]
            return host in LOOPBACK

        def _send(self, code: int, body: bytes, ctype: str) -> None:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, obj: Any, code: int = 200) -> None:
            self._send(code, json.dumps(obj, separators=(",", ":")).encode("utf8"),
                       "application/json")

        def _body(self) -> dict[str, Any] | None:
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                length = -1
            if not 0 <= length <= 65536:
                self.close_connection = True    # body left unread; drop the socket
                return None
            # Always consume the body, or it would be parsed as the next
            # request on this keep-alive connection.
            raw = self.rfile.read(length)
            if "application/json" not in (self.headers.get("Content-Type") or ""):
                return None
            try:
                data = json.loads(raw or b"{}")
            except (json.JSONDecodeError, UnicodeDecodeError):
                return None
            return data if isinstance(data, dict) else None

        # -- routes ------------------------------------------------------

        def do_GET(self) -> None:
            if not self._host_ok():
                return self._json({"error": "forbidden"}, 403)
            path = self.path.split("?", 1)[0]
            if path in ("/", "/index.html"):
                return self._send(200, (STATIC / "index.html").read_bytes(),
                                  "text/html; charset=utf-8")
            if path == "/api/state":
                return self._json(app.state())
            if path == "/api/scope":
                trace = app.engine.scope(1.0)
                return self._json([round(float(v), 3) for v in trace])
            if path == "/api/devices":
                return self._json(app.audio.devices())
            if path == "/api/checks":
                return self._json(app.checks())
            if path == "/api/report":
                return self._json({"text": app.report()})
            if path == "/api/meta":
                return self._json(app.meta())
            if path == "/api/feel":
                return self._json(app.feel_meta())
            self._json({"error": "not found"}, 404)

        def do_POST(self) -> None:
            if not self._host_ok():
                return self._json({"error": "forbidden"}, 403)
            body = self._body()
            if body is None:
                return self._json({"error": "expected a JSON object"}, 400)
            path = self.path.split("?", 1)[0]
            if path == "/api/settings":
                app.settings.update(body)
                return self._json(app.settings.snapshot())
            if path == "/api/test":
                app.engine.test(str(body.get("effect", "")))
                return self._json({"ok": True})
            if path == "/api/record":
                app.record(bool(body.get("on")))
                return self._json({"ok": True})
            if path == "/api/replay":
                name = body.get("file")
                if name:
                    return self._json({"ok": app.start_replay(str(name))})
                app.stop_replay()
                return self._json({"ok": True})
            if path == "/api/recordings/delete":
                error = app.delete_recording(str(body.get("file") or ""))
                return self._json({"ok": error is None, "error": error})
            if path == "/api/sweep":
                if body.get("on"):
                    app.stop_replay()
                    app.engine.start_sweep()
                else:
                    app.engine.stop_sweep()
                return self._json({"ok": True})
            if path == "/api/tone":
                hz = body.get("hz")
                if hz is None:
                    app.engine.stop_tone()
                    return self._json({"ok": True})
                try:
                    hz = float(hz)
                except (TypeError, ValueError):
                    return self._json({"error": "hz must be a number or null"}, 400)
                if hz != hz:                      # NaN
                    return self._json({"error": "hz must be a number or null"}, 400)
                app.stop_replay()
                app.engine.tone(hz)
                return self._json({"ok": True})
            if path == "/api/rescan":
                app.audio.rescan()
                return self._json({"ok": True})
            if path == "/api/connector/setup":
                if app.connector_setup():
                    return self._json({"ok": True})
                running = app.setup_job.state()["running"]
                return self._json({"ok": False, "error": "it is already waiting for the "
                                   "Windows prompt" if running else "this app is not "
                                   "listening for the game (see the checklist)"})
            if path == "/api/update/check":
                app.updates.check_now()
                return self._json(app.update_info())
            if path == "/api/update/apply":
                error = app.start_update()
                return self._json({"ok": error is None, "error": error})
            if path == "/api/startup":
                try:
                    startup_mod.set_enabled(bool(body.get("on")))
                except Exception as e:
                    log.exception("could not change start with Windows")
                    return self._json({"ok": False, "error": f"{type(e).__name__}: {e}",
                                       "startup": startup_mod.is_enabled()})
                return self._json({"ok": True, "startup": startup_mod.is_enabled()})
            if path == "/api/quit":
                # Reply first; the timer then ends the app, which closes this server.
                timer = threading.Timer(0.3, app.request_quit)
                timer.daemon = True
                timer.start()
                return self._json({"ok": True})
            if path == "/api/reload":
                error = app.reload()
                return self._json({"ok": error is None, "error": error})
            self._json({"error": "not found"}, 404)

    return Handler


def serve(app: App, host: str, port: int) -> ThreadingHTTPServer:
    loopback_only = host in ("127.0.0.1", "localhost", "::1")
    httpd = ThreadingHTTPServer((host, port), make_handler(app, loopback_only))
    httpd.daemon_threads = True
    threading.Thread(target=httpd.serve_forever, name="shaker-web", daemon=True).start()
    return httpd
