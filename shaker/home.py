"""Where SC Shaker keeps its files, however it was started.

One data folder, `<home>\\data`, holds settings, certificate, recordings and
the log for the installed app, a git checkout and a plain unpacked folder alike.
"""
from __future__ import annotations

import os
import shutil
from pathlib import Path

CODE_ROOT = Path(__file__).resolve().parent.parent

# What older versions kept in the code folder.
_LEGACY = ("shaker.json", "certs", "captures", "shaker.log")


def install_home() -> Path:
    """`%SC_SHAKER_HOME%` if set, else `%LOCALAPPDATA%\\SC Shaker`."""
    env = os.environ.get("SC_SHAKER_HOME")
    if env:
        return Path(env)
    local = os.environ.get("LOCALAPPDATA")
    base = Path(local) if local else Path.home() / "AppData" / "Local"
    return base / "SC Shaker"


def data_dir(home: Path | None = None) -> Path:
    """The data folder under `home` (default: the install home), created."""
    path = (home or install_home()) / "data"
    path.mkdir(parents=True, exist_ok=True)
    return path


def install_kind(code_root: Path = CODE_ROOT) -> str:
    """"installer", "git" or "folder", by how the code got here."""
    if (code_root.parent.name == "app"
            and (code_root.parent.parent / "launch.pyw").exists()):
        return "installer"
    if (code_root / ".git").exists():
        return "git"
    return "folder"


def migrate_legacy(code_root: Path, data: Path,
                   failed: list[str] | None = None) -> list[str]:
    """Move settings, certificate, recordings and log from the code folder.

    Does nothing when the data folder already has settings. Returns the names
    moved. A move that fails (a file held open by an older copy still running)
    is skipped, its partial copy removed so the next start retries, and
    "name: error" is appended to `failed` if given.
    """
    if (data / "shaker.json").exists():
        return []
    moved: list[str] = []
    for name in _LEGACY:
        src, dst = code_root / name, data / name
        if not src.exists() or dst.exists():
            continue
        try:
            shutil.move(str(src), str(dst))
            moved.append(name)
        except OSError as e:
            if src.exists() and dst.exists():
                if dst.is_dir():
                    shutil.rmtree(dst, ignore_errors=True)
                else:
                    dst.unlink(missing_ok=True)
            if failed is not None:
                failed.append(f"{name}: {e}")
    return moved
