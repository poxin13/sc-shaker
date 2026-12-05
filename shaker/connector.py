"""Check the D-BOX connector and point it at this app.

The game loads D-BOX's client DLL from `C:\\ProgramData\\D-BOX\\...`, which an
ordinary process cannot write. `status()` only reads. Changing the files goes
through `SetupJob`, which starts this module again as administrator behind one
visible Windows prompt (`python -m shaker.connector apply ...`); that helper
reuses the upstream `tools/patch_connector.py` and reports through a result file.
"""
from __future__ import annotations

import argparse
import contextlib
import ctypes
import importlib.util
import io
import json
import logging
import shutil
import sys
import threading
import xml.etree.ElementTree as ET
from ctypes import wintypes
from dataclasses import dataclass
from pathlib import Path

from .home import CODE_ROOT

LIVEMOTION = Path(r"C:\ProgramData\D-BOX\Gaming\LiveMotion")
FOLDERS = ("LiveMotionConnector", "StarCitizen")
HOST = "127.0.0.1"
CN = "LiveMotionComm"
_DLL = "dbxLive64.dll"
_CONFIG = "LiveMotionConnector.config"
_CERT = "livemotion.crt"

ERROR_CANCELLED = 1223
TIMEOUT_S = 120
CANCEL_MESSAGE = "Windows did not allow it. Press Set up connector again and choose Yes."
SETUP_DONE = "Connector set up. Start (or restart) Star Citizen."
WAITING_MESSAGE = ("Waiting for you to accept the Windows prompt. If nothing appears, "
                   "look for a flashing shield on the taskbar and click it.")

log = logging.getLogger("shaker.connector")


@dataclass
class FolderStatus:
    name: str
    exists: bool
    host: str | None
    port: int | None
    cn: str | None
    cert_matches: bool
    # D-BOX's DLL in this folder. The game loads it from its own folder only,
    # and a D-BOX update can remove that copy while the config stays ours.
    dll: bool = True

    def aimed(self, port: int) -> bool:
        """The config and certificate point at this app (the DLL aside)."""
        return (self.exists and self.host == HOST and self.port == port
                and self.cn == CN and self.cert_matches)

    def ok(self, port: int) -> bool:
        return self.aimed(port) and self.dll


@dataclass
class ConnectorStatus:
    installed: bool
    dll_genuine: bool | None
    folders: list[FolderStatus]
    points_here: bool


def _patch_module():
    """tools/patch_connector.py, loaded by path (it is not a package)."""
    spec = importlib.util.spec_from_file_location(
        "patch_connector", CODE_ROOT / "tools" / "patch_connector.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _folder_status(folder: Path, cert_bytes: bytes | None) -> FolderStatus:
    host = port = cn = None
    try:
        root = ET.parse(folder / _CONFIG).getroot()
        host = (root.findtext("ReceiverIpAddress") or "").strip() or None
        cn = (root.findtext("CertificateCommonName") or "").strip() or None
        port = int((root.findtext("ReceiverPort") or "").strip())
    except (OSError, ET.ParseError, ValueError):
        pass
    try:
        matches = (cert_bytes is not None
                   and (folder / _CERT).read_bytes() == cert_bytes)
    except OSError:
        matches = False
    return FolderStatus(folder.name, folder.is_dir(), host, port, cn, matches,
                        (folder / _DLL).is_file())


def status(port: int | None, cert: Path, livemotion: Path = LIVEMOTION) -> ConnectorStatus:
    """Read the connector files now; nothing is cached. Without a port (the
    app could not open one) the connector cannot point here."""
    dll = livemotion / "LiveMotionConnector" / _DLL
    installed = dll.is_file()
    genuine = None
    if installed:
        try:
            genuine = _patch_module().sha256(dll) == _patch_module().GENUINE_DLL_SHA
        except OSError:
            genuine = None
    try:
        cert_bytes = cert.read_bytes()
    except OSError:
        cert_bytes = None
    folders = [_folder_status(livemotion / n, cert_bytes) for n in FOLDERS]
    return ConnectorStatus(installed, genuine, folders,
                           installed and port is not None
                           and all(f.ok(port) for f in folders))


def _run(fn, *args) -> tuple[bool, str]:
    out = io.StringIO()
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            rc = fn(*args)
    except SystemExit as e:
        rc = e.code if isinstance(e.code, int) else 1
        if isinstance(e.code, str):
            out.write(e.code)
    except OSError as e:
        rc = 1
        out.write(f"{e}")
    return rc == 0, out.getvalue().strip()


def _target(livemotion: Path | None):
    mod = _patch_module()
    if livemotion is not None:
        mod.LIVEMOTION = livemotion
        mod.CONNECTOR = livemotion / "LiveMotionConnector"
    return mod


def run_apply(cert_dir: Path, port: int,
              livemotion: Path | None = None) -> tuple[bool, str]:
    mod = _target(livemotion)
    mod.OUR_CERT = cert_dir / _CERT
    if not (mod.CONNECTOR / _DLL).is_file():
        return False, ("The D-BOX connector is not installed. Install the D-BOX "
                       "HaptiSync Center first, then set up again.")
    ok, text = _run(mod.apply, ["StarCitizen"], HOST, port, CN)
    if ok:
        # Upstream copies the DLL only into a game folder it creates; put back
        # one that D-BOX removed from a folder that is still there.
        for name in FOLDERS[1:]:
            dll = Path(mod.LIVEMOTION) / name / _DLL
            if not dll.is_file():
                try:
                    shutil.copy2(mod.CONNECTOR / _DLL, dll)
                except OSError as e:
                    return False, f"{text}\nCould not put back {name}/{_DLL}: {e}".strip()
                text = f"{text}\n  {name}/\n      {_DLL}: put back from LiveMotionConnector".strip()
    return ok, text or ("Connector set up." if ok else "Setup failed.")


def run_restore(cert_dir: Path | None = None,
                livemotion: Path | None = None) -> tuple[bool, str]:
    """Put D-BOX's connector back as it was.

    Upstream's restore copies back the originals that setup kept beside them.
    A folder with no originals kept (one setup created, or one D-BOX re-created
    without a config) would still hold SC Shaker's config and certificate, so
    in every folder whose certificate is still SC Shaker's (from `cert_dir`)
    those two are removed, unless an original of that file was put back.
    D-BOX's own files (its DLL, dbxInfo.xml, the log config) stay.
    """
    mod = _target(livemotion)
    root = Path(mod.LIVEMOTION)
    folders = sorted(p for p in root.iterdir() if p.is_dir()) if root.is_dir() else []
    kept = {(d.name, n) for d in folders for n in (_CONFIG, _CERT)
            if (d / (n + mod.BACKUP_SUFFIX)).exists()}
    ok, text = _run(mod.restore)
    if not ok:
        return False, text or "Restore failed."
    lines = [text] if text else []
    try:
        ours = (cert_dir / _CERT).read_bytes() if cert_dir is not None else None
    except OSError:
        ours = None
    for d in folders if ours else ():
        try:
            if (d / _CERT).read_bytes() != ours:
                continue
        except OSError:
            continue
        for name in (_CONFIG, _CERT):
            path = d / name
            if (d.name, name) in kept or not path.exists():
                continue
            try:
                path.unlink()
            except OSError as e:
                lines.append(f"  {d.name}/{name}: could not remove SC Shaker's ({e})")
                return False, "\n".join(lines)
            lines.append(f"  {d.name}/{name}: removed SC Shaker's")
    return True, "\n".join(lines) or "Connector restored."


def main(argv: list[str] | None = None) -> int:
    """The elevated helper: do the work, write {"ok", "message", "output"} to
    --result. `message` is for people; `output` is upstream's own report."""
    ap = argparse.ArgumentParser(prog="python -m shaker.connector")
    ap.add_argument("action", choices=("apply", "restore"))
    ap.add_argument("--port", type=int)
    ap.add_argument("--cert-dir", type=Path)
    ap.add_argument("--result", type=Path, required=True)
    ap.add_argument("--livemotion", type=Path, help=argparse.SUPPRESS)   # tests
    args = ap.parse_args(argv)
    try:
        if args.action == "apply":
            if args.port is None or args.cert_dir is None:
                ok, msg = False, "apply needs --port and --cert-dir"
            else:
                ok, msg = run_apply(args.cert_dir, args.port, args.livemotion)
        else:
            ok, msg = run_restore(args.cert_dir, args.livemotion)
    except Exception as e:                    # always leave a result behind
        ok, msg = False, f"{type(e).__name__}: {e}"
    output = msg
    if ok and args.action == "apply":
        msg = SETUP_DONE
    args.result.parent.mkdir(parents=True, exist_ok=True)
    args.result.write_text(json.dumps({"ok": ok, "message": msg, "output": output}),
                           encoding="utf8")
    return 0 if ok else 1


# -- starting the helper as administrator -----------------------------------

class _SHELLEXECUTEINFOW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD), ("fMask", ctypes.c_ulong),
        ("hwnd", wintypes.HWND), ("lpVerb", wintypes.LPCWSTR),
        ("lpFile", wintypes.LPCWSTR), ("lpParameters", wintypes.LPCWSTR),
        ("lpDirectory", wintypes.LPCWSTR), ("nShow", ctypes.c_int),
        ("hInstApp", wintypes.HINSTANCE), ("lpIDList", ctypes.c_void_p),
        ("lpClass", wintypes.LPCWSTR), ("hkeyClass", wintypes.HKEY),
        ("dwHotKey", wintypes.DWORD), ("hIconOrMonitor", wintypes.HANDLE),
        ("hProcess", wintypes.HANDLE),
    ]


_SEE_MASK_NOCLOSEPROCESS = 0x40


def _shell32():
    """shell32 with its own copy of the last error, read right after the call
    (ctypes.windll's GetLastError can be overwritten by then)."""
    shell32 = ctypes.WinDLL("shell32", use_last_error=True)
    shell32.ShellExecuteExW.argtypes = [ctypes.POINTER(_SHELLEXECUTEINFOW)]
    shell32.ShellExecuteExW.restype = wintypes.BOOL
    return shell32


def _shell_execute_runas(exe: str, params: str, directory: str) -> int:
    """Start `exe` elevated (one UAC prompt). Returns the process handle;
    raises OSError (winerror 1223 when the user says No)."""
    info = _SHELLEXECUTEINFOW()
    info.cbSize = ctypes.sizeof(info)
    info.fMask = _SEE_MASK_NOCLOSEPROCESS
    info.lpVerb, info.lpFile = "runas", exe
    info.lpParameters, info.lpDirectory = params, directory
    info.nShow = 0
    if not _shell32().ShellExecuteExW(ctypes.byref(info)):
        raise ctypes.WinError(ctypes.get_last_error())
    return info.hProcess or 0


def _wait_process(handle: int, timeout_s: float) -> bool:
    """True once the process has ended, False on timeout. Closes the handle."""
    if not handle:
        return True
    k32 = ctypes.windll.kernel32
    k32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    k32.CloseHandle.argtypes = [wintypes.HANDLE]
    try:
        return k32.WaitForSingleObject(handle, int(timeout_s * 1000)) == 0
    finally:
        k32.CloseHandle(handle)


class SetupJob:
    """One elevated setup at a time; `state()` never stays stuck at running."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._running = False
        self._ok: bool | None = None
        self._message = ""

    def state(self) -> dict:
        with self._lock:
            return {"running": self._running, "ok": self._ok, "message": self._message}

    def _finish(self, ok: bool, message: str) -> None:
        with self._lock:
            self._running, self._ok, self._message = False, ok, message

    def start(self, port: int, cert_dir: Path, result: Path) -> None:
        with self._lock:
            if self._running:
                return
            self._running, self._ok = True, None
            self._message = WAITING_MESSAGE
        threading.Thread(target=self._run, args=(port, cert_dir, result),
                         name="shaker-connector-setup", daemon=True).start()

    def _run(self, port: int, cert_dir: Path, result: Path) -> None:
        try:
            result.unlink(missing_ok=True)
            pyw = Path(sys.executable).with_name("pythonw.exe")
            exe = str(pyw if pyw.is_file() else sys.executable)
            # -E -s: no PYTHON* variables or user site-packages from elsewhere.
            # The working folder is the code folder, so -m finds this package.
            params = (f'-E -s -m shaker.connector apply --port {port} '
                      f'--cert-dir "{cert_dir}" --result "{result}"')
            try:
                handle = _shell_execute_runas(exe, params, str(CODE_ROOT))
            except OSError as e:
                if getattr(e, "winerror", None) == ERROR_CANCELLED:
                    return self._finish(False, CANCEL_MESSAGE)
                return self._finish(False, f"Could not start the setup: {e}")
            if not _wait_process(handle, TIMEOUT_S):
                return self._finish(False, "The setup took too long and was given up.")
            try:
                data = json.loads(result.read_text(encoding="utf8"))
                ok, message = bool(data.get("ok")), str(data.get("message", ""))
                output = data.get("output")
            except (OSError, ValueError, AttributeError):
                return self._finish(False, "The setup stopped without a result. "
                                           "Press Set up connector to try again.")
            log.info("connector setup %s:\n%s", "done" if ok else "failed",
                     output or message)
            return self._finish(ok, message)
        except Exception as e:                # never leave it at running
            self._finish(False, f"Setup failed: {e}")


if __name__ == "__main__":
    sys.exit(main())
