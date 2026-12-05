"""`python -m shaker` -- start the game server, the sound output and the page.

Normally started without a console (see run-shaker.bat). It then lives in the
notification area: the tray icon is the sign that it is running. Starting it a
second time does not start a second copy; it opens the control page of the one
already running.
"""
from __future__ import annotations

import argparse
import json
import logging
import logging.handlers
import sys
import threading
import urllib.request
import webbrowser

from . import __version__
from .app import App
from .cert import ensure_cert
from .home import CODE_ROOT, data_dir, migrate_legacy
from .web import serve


def already_running(url: str) -> bool:
    """True if an SC Shaker control page already answers at `url`."""
    try:
        with urllib.request.urlopen(url + "api/meta", timeout=0.7) as resp:
            meta = json.loads(resp.read())
        return isinstance(meta, list) and any(m.get("id") == "weapon" for m in meta)
    except Exception:
        return False


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        prog="shaker",
        description="Drive a bass shaker from Star Citizen's haptic telemetry.")
    ap.add_argument("--version", action="version", version=f"sc-shaker {__version__}")
    ap.add_argument("--port", type=int, default=51666,
                    help="port the game connects to; must match the connector "
                         "config (default 51666)")
    ap.add_argument("--ui-port", type=int, default=8765,
                    help="port for the control page (default 8765)")
    ap.add_argument("--ui-host", default="127.0.0.1",
                    help="address for the control page; 0.0.0.0 lets a tablet "
                         "on your network reach it (default 127.0.0.1)")
    ap.add_argument("--open", action="store_true",
                    help="open the control page on start")
    ap.add_argument("--no-tray", action="store_true",
                    help="no notification-area icon; run until Ctrl+C")
    ap.add_argument("--no-browser", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--replay", metavar="FILE", default=None,
                    help="replay a recording from captures/ on start")
    ap.add_argument("--plaintext", action="store_true",
                    help="serve the game port without TLS (testing only)")
    ap.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args(argv)

    root = data_dir()
    failed: list[str] = []
    copied: list[str] = []
    moved = migrate_legacy(CODE_ROOT, root, failed, copied)  # before the log file is opened
    handlers: list[logging.Handler] = [logging.handlers.RotatingFileHandler(
        root / "shaker.log", maxBytes=512_000, backupCount=1, encoding="utf8")]
    if sys.stderr is not None:              # absent when started without a console
        handlers.append(logging.StreamHandler())
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO, handlers=handlers,
        format="%(asctime)s %(levelname)-5s %(message)s", datefmt="%H:%M:%S")
    log = logging.getLogger("shaker")
    for problem in failed:
        log.warning("could not move %s", problem)
    if moved:
        log.info("moved %s from %s to %s", ", ".join(moved), CODE_ROOT, root)
    if copied:
        log.info("%s %s on another drive, so copied to %s and then removed from %s",
                 ", ".join(copied), "was" if len(copied) == 1 else "were", root, CODE_ROOT)

    url = f"http://127.0.0.1:{args.ui_port}/"
    if already_running(url):
        log.info("already running; opening %s", url)
        webbrowser.open(url)
        return 0

    first_run = not (root / "shaker.json").exists()
    if not args.plaintext:
        try:
            if ensure_cert(root / "certs"):
                log.info("created the TLS certificate in %s", root / "certs")
        except OSError as e:
            log.error("could not create the TLS certificate: %s", e)
    app = App(root)
    if not app.start_game_server(args.port, plaintext=args.plaintext):
        log.error("%s", app.game_error)   # the page shows this too; keep running
    app.start()

    try:
        serve(app, args.ui_host, args.ui_port)
    except OSError as e:
        log.error("cannot open the control page on port %d: %s", args.ui_port, e)
        app.stop()
        return 2
    log.info("sc-shaker %s running; control page: %s", __version__, url)
    if args.replay:
        if not app.start_replay(args.replay):
            log.error("no recording named %s in %s", args.replay, app.captures)
    if (args.open or first_run) and not args.no_browser:
        webbrowser.open(url)

    if not args.no_tray:
        from .tray import run_tray
        if run_tray(app, url, on_quit=app.stop):
            log.info("stopped from the tray")
            return 0
        log.warning("no tray icon available; running until Ctrl+C")

    leave = threading.Event()
    app.quit_callback = leave.set
    try:
        while not leave.wait(1.0):
            pass
    except KeyboardInterrupt:
        log.info("stopping")
    finally:
        app.stop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
