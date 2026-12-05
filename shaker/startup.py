"""Start SC Shaker with Windows, by a shortcut in the user's Startup folder.

Off unless the user turns it on. The switch is only the shortcut's existence;
nothing is stored in the settings.
"""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

from .home import CODE_ROOT, install_home, install_kind

LINK_NAME = "SC Shaker.lnk"
_CREATE_NO_WINDOW = 0x08000000

# Paths reach PowerShell through environment variables, never through the
# script text, so spaces, accents and apostrophes cannot change what it runs.
_MAKE_LINK = (
    "$s=(New-Object -ComObject WScript.Shell).CreateShortcut($env:SHAKER_LNK);"
    "$s.TargetPath=$env:SHAKER_TARGET;"
    "$s.Arguments=$env:SHAKER_ARGS;"
    "$s.WorkingDirectory=$env:SHAKER_WORKDIR;"
    "$s.IconLocation=$env:SHAKER_ICON;"
    "$s.WindowStyle=7;"
    "$s.Description='SC Shaker';"
    "$s.Save()"
)


def startup_folder() -> Path:
    """`%APPDATA%\\Microsoft\\Windows\\Start Menu\\Programs\\Startup`."""
    appdata = os.environ.get("APPDATA")
    base = Path(appdata) if appdata else Path.home() / "AppData" / "Roaming"
    return base / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"


def launch_target(code_root: Path, home: Path) -> tuple[Path, str, Path, Path]:
    """What the shortcut runs: program, arguments, working folder, and its
    icon. The private Python gets -E -s, and the icon is the install folder's
    own (it outlives version folders), as with the installer's shortcuts."""
    if install_kind(code_root) == "installer":
        return (home / "python" / "pythonw.exe", f'-E -s "{home / "launch.pyw"}"', home,
                home / "shaker.ico")
    return (code_root / "run-shaker.bat", "", code_root,
            code_root / "shaker" / "static" / "shaker.ico")


def is_enabled(folder: Path | None = None) -> bool:
    return ((folder or startup_folder()) / LINK_NAME).exists()


def set_enabled(on: bool, folder: Path | None = None) -> None:
    link = (folder or startup_folder()) / LINK_NAME
    if not on:
        link.unlink(missing_ok=True)
        return
    target, args, workdir, icon = launch_target(CODE_ROOT, install_home())
    link.parent.mkdir(parents=True, exist_ok=True)
    env = {**os.environ,
           "SHAKER_LNK": str(link), "SHAKER_TARGET": str(target),
           "SHAKER_ARGS": args, "SHAKER_WORKDIR": str(workdir),
           "SHAKER_ICON": str(icon)}
    subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-Command", _MAKE_LINK],
        env=env, check=True, capture_output=True, timeout=30,
        creationflags=_CREATE_NO_WINDOW)
