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


def _move_dir(src: Path, dst: Path) -> list[str]:
    """Move a folder without ever deleting the only complete copy.

    Renames when it can. Otherwise copies the tree, then removes source files
    one at a time; a file that cannot be removed stays in `src`. Returns
    "path: error" for each file left behind.
    """
    try:
        os.replace(src, dst)
        return []
    except OSError:
        pass
    shutil.copytree(src, dst)
    left: list[str] = []
    for f in sorted(p for p in src.rglob("*") if p.is_file() or p.is_symlink()):
        try:
            f.unlink()
        except OSError as e:
            left.append(f"{f.relative_to(src.parent).as_posix()}: {e}")
    for d in sorted((p for p in src.rglob("*") if p.is_dir()), reverse=True):
        try:
            d.rmdir()
        except OSError:
            pass
    if not left:
        try:
            src.rmdir()
        except OSError:
            pass
    return left


def _same_drive(a: Path, b: Path) -> bool:
    """Whether a move from `a` into folder `b` is a rename, not a copy."""
    try:
        return os.stat(a).st_dev == os.stat(b).st_dev
    except OSError:
        return True


def migrate_legacy(code_root: Path, data: Path,
                   failed: list[str] | None = None,
                   copied: list[str] | None = None) -> list[str]:
    """Move settings, certificate, recordings and log from the code folder.

    Does nothing when the data folder already has settings, so once
    data/shaker.json exists nothing is moved again. Returns the names moved;
    those that were on another drive (copied, then removed from the code
    folder) are also appended to `copied` if given. Anything that cannot be
    moved (a file held open by an older copy still running) stays in the code
    folder, and "name: error" is appended to `failed` if given. Nothing is
    ever deleted unless a copy of it exists in the data folder.
    """
    if (data / "shaker.json").exists():
        return []
    moved: list[str] = []
    for name in _LEGACY:
        src, dst = code_root / name, data / name
        if not src.exists() or dst.exists():
            continue
        across = not _same_drive(src, data)
        try:
            if src.is_dir():
                left = _move_dir(src, dst)
                if left:
                    if failed is not None:
                        failed.extend(left)
                    continue
            else:
                shutil.move(str(src), str(dst))
            moved.append(name)
            if across and copied is not None:
                copied.append(name)
        except OSError as e:
            if not src.is_dir() and src.exists() and dst.exists():
                dst.unlink(missing_ok=True)      # partial copy of a file
            if failed is not None:
                failed.append(f"{name}: {e}")
    return moved
