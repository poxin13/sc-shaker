"""Find the game, its branch and its D-BOX log lines.

Only three things are read from the game: the lines of `Game.log` that contain
`DBOX`, `build_manifest.id`, and whether a process named `StarCitizen.exe`
exists (by name only; no process is opened).
"""
from __future__ import annotations

import ctypes
import json
import os
import re
import time
from collections import deque
from ctypes import wintypes
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

CHANNELS = ("LIVE", "PTU", "EPTU", "TECH-PREVIEW", "HOTFIX")
DEFAULT_ROOT = Path(r"C:\Program Files\Roberts Space Industries\StarCitizen")

_FOLDER = re.compile(r"[A-Za-z]:\\(?:[^\"',\r\n]*?\\)?StarCitizen(?![\w-])", re.IGNORECASE)
_STAMP = re.compile(r"<(\d{4})-(\d\d)-(\d\d)T(\d\d):(\d\d):(\d\d)(?:\.(\d{1,6}))?Z>")

FILES_EVERY = 30.0
PROCESS_EVERY = 3.0


def _launcher_logs_dir() -> Path:
    return Path(os.environ.get("APPDATA", "")) / "rsilauncher" / "logs"


def launcher_roots(logs_dir: Path | None = None) -> list[Path]:
    """`StarCitizen` folders the RSI Launcher logs name (existing, unique)."""
    logs_dir = logs_dir or _launcher_logs_dir()
    roots: list[Path] = []
    seen: set[str] = set()
    try:
        logs = sorted(logs_dir.glob("*.log"))
    except OSError:
        return roots
    for log in logs:
        try:
            text = log.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for found in _FOLDER.findall(text.replace("\\\\", "\\")):
            key = os.path.normcase(os.path.normpath(found))
            if key in seen:
                continue
            seen.add(key)
            path = Path(found)
            if path.is_dir():
                roots.append(path)
    return roots


@dataclass
class Channel:
    name: str
    folder: Path
    branch: str | None
    build: str | None


def _manifest(folder: Path) -> tuple[str | None, str | None]:
    try:
        data = json.loads((folder / "build_manifest.id").read_text(encoding="utf-8-sig"))
        info = data["Data"]
        branch, build = info.get("Branch"), info.get("RequestedP4ChangeNum")
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None, None
    return (str(branch) if branch is not None else None,
            str(build) if build is not None else None)


def find_channels(roots: list[Path] | None = None) -> list[Channel]:
    if roots is None:
        roots = [DEFAULT_ROOT] + launcher_roots()
    channels: list[Channel] = []
    seen: set[str] = set()
    for root in roots:
        for name in CHANNELS:
            folder = Path(root) / name
            key = os.path.normcase(os.path.normpath(folder))
            if key in seen:
                continue
            if (folder / "Game.log").exists() or (folder / "build_manifest.id").exists():
                seen.add(key)
                channels.append(Channel(name, folder, *_manifest(folder)))
    return channels


def dbox_lines(game_log: Path, last: int = 5) -> list[str]:
    """The newest `last` lines of `Game.log` containing DBOX, newest last."""
    lines: deque[str] = deque(maxlen=max(last, 0))
    try:
        with open(game_log, encoding="utf-8", errors="replace") as handle:
            for line in handle:
                if "DBOX" in line:
                    lines.append(line.rstrip("\r\n"))
    except OSError:
        return []
    return list(lines)


def last_dbox_setup(game_log: Path) -> float | None:
    """Epoch seconds of the newest `<DBOX Initialized>` line, or None."""
    newest: float | None = None
    try:
        with open(game_log, encoding="utf-8", errors="replace") as handle:
            for line in handle:
                if "<DBOX Initialized>" not in line:
                    continue
                match = _STAMP.search(line)
                if not match:
                    continue
                y, mo, d, h, mi, s, frac = match.groups()
                micro = int((frac or "0").ljust(6, "0"))
                try:
                    stamp = datetime(int(y), int(mo), int(d), int(h), int(mi), int(s),
                                     micro, tzinfo=timezone.utc).timestamp()
                except ValueError:
                    continue
                if newest is None or stamp >= newest:
                    newest = stamp
    except OSError:
        return None
    return newest


class _ProcessEntry(ctypes.Structure):
    _fields_ = [
        ("dwSize", wintypes.DWORD),
        ("cntUsage", wintypes.DWORD),
        ("th32ProcessID", wintypes.DWORD),
        ("th32DefaultHeapID", ctypes.c_size_t),
        ("th32ModuleID", wintypes.DWORD),
        ("cntThreads", wintypes.DWORD),
        ("th32ParentProcessID", wintypes.DWORD),
        ("pcPriClassBase", wintypes.LONG),
        ("dwFlags", wintypes.DWORD),
        ("szExeFile", wintypes.WCHAR * 260),
    ]


_TH32CS_SNAPPROCESS = 0x2


def game_running(name: str = "StarCitizen.exe") -> bool:
    """Whether a process with this image name exists (names only, no handle)."""
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    kernel32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
    kernel32.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.POINTER(_ProcessEntry)]
    kernel32.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(_ProcessEntry)]
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    snapshot = kernel32.CreateToolhelp32Snapshot(_TH32CS_SNAPPROCESS, 0)
    if snapshot is None or snapshot == wintypes.HANDLE(-1).value:
        return False
    try:
        entry = _ProcessEntry()
        entry.dwSize = ctypes.sizeof(_ProcessEntry)
        wanted = name.lower()
        more = kernel32.Process32FirstW(snapshot, ctypes.byref(entry))
        while more:
            if entry.szExeFile.lower() == wanted:
                return True
            more = kernel32.Process32NextW(snapshot, ctypes.byref(entry))
        return False
    finally:
        kernel32.CloseHandle(snapshot)


class GameWatch:
    """Cheap, cached view of the installed game for the page and the report."""

    def __init__(self, roots: list[Path] | None = None,
                 clock: Callable[[], float] = time.monotonic,
                 running: Callable[[], bool] = game_running):
        self._roots = roots
        self._clock = clock
        self._running_fn = running
        self._files_at: float | None = None
        self._running_at: float | None = None
        self._channels: list[Channel] = []
        self._last_dbox: float | None = None
        self._last_dbox_channel: str | None = None
        self._running = False

    def _due(self, at: float | None, every: float, now: float) -> bool:
        return at is None or now - at >= every

    def snapshot(self) -> dict:
        now = self._clock()
        if self._due(self._files_at, FILES_EVERY, now):
            self._files_at = now
            self._channels = find_channels(self._roots)
            self._last_dbox, self._last_dbox_channel = None, None
            for channel in self._channels:
                stamp = last_dbox_setup(channel.folder / "Game.log")
                if stamp is not None and (self._last_dbox is None or stamp > self._last_dbox):
                    self._last_dbox, self._last_dbox_channel = stamp, channel.name
        if self._due(self._running_at, PROCESS_EVERY, now):
            self._running_at = now
            self._running = bool(self._running_fn())
        return {"channels": list(self._channels), "running": self._running,
                "last_dbox": self._last_dbox, "last_dbox_channel": self._last_dbox_channel}
