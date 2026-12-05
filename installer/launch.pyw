"""Start the installed SC Shaker: run whichever version app/current.txt names.

Lives in the install folder next to python/ and app/. The shortcut and the
updater both start it with the private pythonw.exe. After an update it is
given `--after-pid N` and waits for the old copy to exit before starting the
new one, so the two never fight over the ports.
"""
import ctypes
import os
import sys
import time
import traceback
from pathlib import Path

SYNCHRONIZE = 0x00100000
WAIT_TIMEOUT = 0x102


def wait_for_exit(pid, timeout=20.0):
    """Block until process `pid` has ended, or `timeout` seconds."""
    kernel32 = ctypes.windll.kernel32
    kernel32.OpenProcess.restype = ctypes.c_void_p
    kernel32.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
    kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
    handle = kernel32.OpenProcess(SYNCHRONIZE, False, pid)
    if not handle:                                  # already gone
        return
    try:
        kernel32.WaitForSingleObject(handle, int(timeout * 1000))
    finally:
        kernel32.CloseHandle(handle)


def main(argv=None, home=None, run=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    home = Path(home) if home else Path(__file__).resolve().parent
    try:
        if argv[:1] == ["--after-pid"] and len(argv) >= 2:
            wait_for_exit(int(argv[1]))
            argv = argv[2:]
        version = home / "app" / (home / "app" / "current.txt").read_text(
            encoding="utf8").strip()
        os.environ["SC_SHAKER_HOME"] = str(home)
        os.chdir(version)
        sys.path.insert(0, str(version))
        if run is None:
            from shaker.__main__ import main as run
        return run(argv)
    except Exception:
        # No console under pythonw: leave a note where the app's log lives.
        try:
            (home / "data").mkdir(exist_ok=True)
            (home / "data" / "launch-error.txt").write_text(
                time.strftime("%Y-%m-%d %H:%M:%S\n") + traceback.format_exc(),
                encoding="utf8")
        except OSError:
            pass
        return 1


if __name__ == "__main__":
    sys.exit(main())
