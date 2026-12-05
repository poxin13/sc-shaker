"""Finding a newer release on GitHub and installing it next to the running one.

The installed layout keeps every version in `<home>\\app\\<version>` and the
launcher reads `app\\current.txt` to pick one. An update is built in a
`.partial` folder and only becomes the current version when `current.txt` is
rewritten, last, so a failure at any earlier step leaves the old version
untouched.

The only network use is GitHub: the releases API and the release archive.
"""
from __future__ import annotations

import json
import logging
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from . import __version__

REPO = "poxin13/sc-shaker"
CHECK_EVERY = 24 * 3600.0
PIP_TIMEOUT_S = 600
_VERSION = re.compile(r"v?(\d+(?:\.\d+)*)")
CREATE_NO_WINDOW = 0x08000000
DETACHED_PROCESS = 0x00000008
CREATE_NEW_PROCESS_GROUP = 0x00000200

log = logging.getLogger("shaker.updates")


@dataclass
class Release:
    version: str
    tag: str
    notes_url: str
    zip_url: str


def parse_version(s: str) -> tuple[int, ...] | None:
    """`v0.2.0` or `0.2.0` as (0, 2, 0); anything else is None."""
    m = _VERSION.fullmatch(str(s).strip())
    return tuple(int(p) for p in m.group(1).split(".")) if m else None


def is_newer(candidate: str, current: str) -> bool:
    new, old = parse_version(candidate), parse_version(current)
    return new is not None and old is not None and new > old


def _release_from_tag(tag: str, notes_url: str) -> Release | None:
    if parse_version(tag) is None:
        return None
    return Release(
        version=tag.strip().lstrip("v"), tag=tag, notes_url=notes_url,
        zip_url=f"https://github.com/{REPO}/archive/refs/tags/{tag}.zip")


def _request(url: str) -> urllib.request.Request:
    return urllib.request.Request(url, headers={"User-Agent": f"sc-shaker/{__version__}"})


def fetch_latest(timeout: float = 10.0) -> Release | None:
    """The latest published release, or None on any error (including no release yet)."""
    try:
        req = _request(f"https://api.github.com/repos/{REPO}/releases/latest")
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read())
        return _release_from_tag(
            str(data["tag_name"]),
            str(data.get("html_url") or f"https://github.com/{REPO}/releases"))
    except urllib.error.HTTPError as e:
        if e.code != 404:               # 404 is normal until the first release
            log.info("update check failed: HTTP %s", e.code)
    except Exception as e:
        log.info("update check failed: %s", e)
    return None


class UpdateChecker:
    """Asks GitHub for the latest release at most once a day.

    The time of the last check and what it found are kept in `data/update.json`
    so a restart does not ask again.
    """

    def __init__(self, data: Path, current: str,
                 fetch: Callable[[], Release | None] = fetch_latest,
                 now: Callable[[], float] = time.time) -> None:
        self.path = Path(data) / "update.json"
        self.current = current
        self._fetch, self._now = fetch, now
        self._lock = threading.Lock()
        self._checked = 0.0
        self._release: Release | None = None
        self._load()

    def _load(self) -> None:
        try:
            stored = json.loads(self.path.read_text(encoding="utf8"))
            self._checked = float(stored.get("checked", 0.0))
            found = stored.get("release")
            if isinstance(found, dict):
                self._release = Release(*(str(found[k]) for k in
                                          ("version", "tag", "notes_url", "zip_url")))
        except (OSError, ValueError, TypeError, KeyError, AttributeError):
            self._checked, self._release = 0.0, None

    def _save(self) -> None:
        body = {"checked": self._checked,
                "release": self._release.__dict__ if self._release else None}
        try:
            self.path.write_text(json.dumps(body), encoding="utf8")
        except OSError:
            pass                                # a read-only folder just means asking again

    @property
    def available(self) -> Release | None:
        with self._lock:
            r = self._release
        return r if r is not None and is_newer(r.version, self.current) else None

    def maybe_check(self, enabled: bool) -> None:
        if not enabled:
            return
        with self._lock:
            if 0 <= self._now() - self._checked < CHECK_EVERY:
                return
        self.check_now()

    def check_now(self) -> None:
        """Ask now, whatever the clock says."""
        found = self._fetch()
        with self._lock:
            self._checked = self._now()
            if found is not None:           # offline or no release: keep what we knew
                self._release = found
            self._save()


# -- installing ---------------------------------------------------------------

def private_python() -> Path:
    """The console python.exe next to the running interpreter."""
    return Path(sys.executable).with_name("python.exe")


def download_file(url: str, dest: Path) -> None:
    with urllib.request.urlopen(_request(url), timeout=60) as resp, \
            open(dest, "wb") as out:
        shutil.copyfileobj(resp, out)


class UpdateError(Exception):
    """A failure the page can show as it is."""


def failure_message(error: BaseException) -> str:
    """What the page says after a failed update; it always offers the installer."""
    text = str(error) if isinstance(error, UpdateError) else f"{type(error).__name__}: {error}"
    text = text.strip().rstrip(".")
    return f"{text}. Press Update now to try again, or run the installer again."


def _tail(output: bytes, lines: int) -> list[str]:
    text = output.decode("utf-8", errors="replace")
    return [line for line in text.splitlines() if line.strip()][-lines:]


def pip_install(python_exe: Path, app_dir: Path) -> None:
    # -E -s and --isolated, as in the installer: ignore PYTHON* and PIP_*
    # variables, pip settings and user site-packages from elsewhere.
    # -X utf8: its output is read back, and may carry any user name.
    try:
        done = subprocess.run(
            [str(python_exe), "-E", "-s", "-X", "utf8", "-m", "pip", "install",
             "--isolated", "--no-input", "--disable-pip-version-check",
             "-r", str(Path(app_dir) / "shaker" / "requirements.txt")],
            capture_output=True, timeout=PIP_TIMEOUT_S, creationflags=CREATE_NO_WINDOW)
    except subprocess.TimeoutExpired:
        log.warning("pip took more than %d seconds; stopped", PIP_TIMEOUT_S)
        raise UpdateError(f"Installing the Python packages took more than "
                          f"{PIP_TIMEOUT_S // 60} minutes. Check your internet "
                          f"connection") from None
    if done.returncode != 0:
        log.warning("pip failed (exit code %d):\n%s", done.returncode,
                    "\n".join(_tail(done.stderr, 30)))
        why = " ".join(_tail(done.stderr, 3)) or f"exit code {done.returncode}"
        raise UpdateError(f"Could not install the Python packages ({why})")


def launch_launcher(home: Path, after_pid: int) -> None:
    """Start the launcher detached; it waits for `after_pid` to end, then runs
    whatever `current.txt` names."""
    subprocess.Popen(
        [str(home / "python" / "pythonw.exe"), "-E", "-s", str(home / "launch.pyw"),
         "--after-pid", str(after_pid)],
        cwd=str(home), close_fds=True,
        creationflags=DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP)


def _extract(zip_path: Path, target: Path) -> None:
    """Unpack GitHub's archive without its single top folder, refusing any
    member that would land outside `target`."""
    root = target.resolve()
    with zipfile.ZipFile(zip_path) as z:
        for info in z.infolist():
            parts = info.filename.split("/")[1:]        # drop `sc-shaker-0.3.0/`
            if not any(parts):
                continue
            dest = (root.joinpath(*parts)).resolve()
            if root not in dest.parents:
                raise ValueError(f"unsafe path in the update: {info.filename}")
            if info.is_dir():
                dest.mkdir(parents=True, exist_ok=True)
                continue
            dest.parent.mkdir(parents=True, exist_ok=True)
            with z.open(info) as src, open(dest, "wb") as out:
                shutil.copyfileobj(src, out)


def _write_current(app: Path, version: str) -> None:
    tmp = app / "current.txt.tmp"
    tmp.write_text(version, encoding="utf8")
    os.replace(tmp, app / "current.txt")


def apply_update(release: Release, home: Path, *,
                 download: Callable[[str, Path], None] = download_file,
                 install_requirements: Callable[[Path, Path], None] = pip_install,
                 launch: Callable[..., None] = launch_launcher) -> None:
    """Install `release` beside the running version, make it current, start it.

    Raises on any failure before `current.txt` is rewritten, after removing
    what was built; the old version stays current.
    """
    version = release.version
    if parse_version(version) is None or "/" in version or "\\" in version:
        raise ValueError(f"not a version number: {version!r}")
    app, downloads = home / "app", home / "downloads"
    final, partial = app / version, app / f"{version}.partial"
    archive = downloads / f"{release.tag}.zip"
    try:
        previous = (app / "current.txt").read_text(encoding="utf8").strip()
    except OSError:
        previous = ""
    if version == previous:
        raise ValueError(f"{version} is already the current version")
    downloads.mkdir(parents=True, exist_ok=True)
    switched = False
    try:
        shutil.rmtree(partial, ignore_errors=True)
        download(release.zip_url, archive)
        partial.mkdir(parents=True)
        _extract(archive, partial)
        install_requirements(private_python(), partial)
        shutil.rmtree(final, ignore_errors=True)
        os.replace(partial, final)
        _write_current(app, version)
        switched = True
    except BaseException:
        shutil.rmtree(partial, ignore_errors=True)
        if not switched:
            shutil.rmtree(final, ignore_errors=True)    # renamed, but never made current
        raise
    finally:
        archive.unlink(missing_ok=True)
    keep = {version, previous}
    for d in app.iterdir():
        if d.is_dir() and d.name not in keep:
            shutil.rmtree(d, ignore_errors=True)
    launch(home, after_pid=os.getpid())
