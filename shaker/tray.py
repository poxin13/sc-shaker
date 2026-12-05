"""The notification-area icon: shows the app is running, and how to reach it.

The icon is amber while Star Citizen is connected, grey while waiting for it,
and red while muted. Double-clicking it opens the control page; the menu also
has Mute and Quit. Nothing else in the app has a window, so this is the only
visible sign that it is running.

`pystray` and `Pillow` are optional: without them the app still runs, from a
console, exactly as before.
"""
from __future__ import annotations

import logging
import subprocess
import threading
import webbrowser
from typing import Any, Callable

from .app import App

log = logging.getLogger("shaker.tray")

AMBER, GREY, RED, HULL = "#f0a53a", "#8e98ab", "#e5564b", "#161b24"


def draw_icon(colour: str, size: int = 64):
    """A square with one cycle of a wave across it, in the given colour."""
    import math

    from PIL import Image, ImageDraw

    scale = 4                                  # draw large, shrink for smooth edges
    big = size * scale
    img = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((0, 0, big - 1, big - 1), radius=big // 6, fill=HULL)
    pad = big * 0.16
    points = []
    for i in range(101):
        x = pad + (big - 2 * pad) * i / 100
        # a hit ringing out: a sine that decays left to right
        y = big / 2 - math.sin(i / 100 * 2.5 * 2 * math.pi) * math.exp(-i / 55) * big * 0.34
        points.append((x, y))
    d.line(points, fill=colour, width=int(big * 0.085), joint="curve")
    return img.resize((size, size), Image.LANCZOS)


def write_ico(path) -> None:
    """Save the amber icon as a multi-size .ico, for the desktop shortcut."""
    draw_icon(AMBER, 256).save(path, format="ICO",
                               sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (256, 256)])


def run_tray(app: App, url: str, on_quit: Callable[[], None]) -> bool:
    """Show the icon and block until Quit. Returns False if it cannot be shown."""
    try:
        import pystray
    except Exception:
        return False

    icons = {c: draw_icon(c) for c in (AMBER, GREY, RED)}
    stop = threading.Event()

    def game_line(_item: Any = None) -> str:
        if app.game_error:
            return "Cannot listen for the game"
        if app.service._clients > 0:
            return "Star Citizen connected"
        return "Waiting for Star Citizen"

    def open_page(_icon: Any = None, _item: Any = None) -> None:
        webbrowser.open(url)

    def toggle_mute(_icon: Any = None, _item: Any = None) -> None:
        app.settings.update({"muted": not app.settings.data["muted"]})

    def reload(icon: Any, _item: Any = None) -> None:
        error = app.reload()
        try:
            icon.notify(error or "Settings and effects loaded again. "
                        "Star Citizen stays connected.", "SC Shaker")
        except Exception:
            pass

    def copy_report(icon: Any, _item: Any = None) -> None:
        try:
            # clip.exe reads UTF-16 when it starts with a byte-order mark;
            # CREATE_NO_WINDOW stops a console flashing under pythonw.
            subprocess.run(["clip"], input=app.report().encode("utf-16"),
                           creationflags=0x08000000, check=True)
            message = "Report copied. Paste it into your GitHub issue."
        except Exception:
            log.exception("could not copy the report")
            message = "Could not copy the report. Use the button on the control page."
        try:
            icon.notify(message, "SC Shaker")
        except Exception:
            pass

    def quit_app(icon: Any, _item: Any = None) -> None:
        stop.set()
        icon.stop()

    menu = pystray.Menu(
        pystray.MenuItem("Open control page", open_page, default=True),
        pystray.MenuItem(game_line, None, enabled=False),
        pystray.MenuItem("Report a bug (copies your setup details)", copy_report),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Mute", toggle_mute,
                         checked=lambda _item: bool(app.settings.data["muted"])),
        pystray.MenuItem("Reload settings file", reload),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Quit SC Shaker", quit_app),
    )
    icon = pystray.Icon("sc-shaker", icons[GREY], "SC Shaker", menu)
    app.quit_callback = lambda: quit_app(icon)

    def watch() -> None:
        shown = None
        while not stop.wait(1.0):
            muted = bool(app.settings.data["muted"])
            connected = app.service._clients > 0
            colour = RED if muted else (AMBER if connected else GREY)
            state = (colour, game_line())
            if state != shown:
                shown = state
                icon.icon = icons[colour]
                icon.title = "SC Shaker: " + game_line() + (", muted" if muted else "")
                icon.update_menu()

    def setup(icon: Any) -> None:
        icon.visible = True
        log.info("tray icon shown")
        threading.Thread(target=watch, name="shaker-tray", daemon=True).start()
        try:
            icon.notify("Running in the notification area. Double-click the icon "
                        "for the control page.", "SC Shaker")
        except Exception:
            pass                                # notifications are a nicety

    try:
        icon.run(setup=setup)
    except Exception:
        app.quit_callback = None
        return False
    on_quit()
    return True
