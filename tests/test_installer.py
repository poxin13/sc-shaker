"""The installer, the uninstaller and the double-click starter, run for real.

Every run stays inside temporary folders: the installer always gets -Home
<tmp>, -NoShortcuts (no Desktop, Start Menu or Startup shortcut, no Apps &
features entry), -NoStart and -UiPort on a free port, so a copy of SC Shaker
already running on this computer (port 8765) is never asked to quit. The
uninstaller always gets -NoShortcuts and -SkipConnector (no Windows prompt).

The `slow` tests install the real Python packages from PyPI (a minute or two
each). The Python package itself is downloaded once into pytest's cache.
"""
from __future__ import annotations

import hashlib
import http.server
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.request
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest
from conftest import stand_in_python, wait_started

from shaker import connector
from shaker.cert import ensure_cert

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="the installer is for Windows")

REPO = Path(__file__).resolve().parent.parent
INSTALLER = REPO / "installer"
INSTALL_PS1 = INSTALLER / "install.ps1"
UNINSTALL_PS1 = INSTALLER / "uninstall.ps1"
STARTER_BAT = INSTALLER / "Install-SC-Shaker.bat"
VERSION = re.search(r'__version__ = "([^"]+)"',
                    (REPO / "shaker" / "__init__.py").read_text(encoding="utf8")).group(1)
NUPKG_URL = "https://api.nuget.org/v3-flatcontainer/python/3.13.17/python.3.13.17.nupkg"
NUPKG_SHA256 = "dce409744b088f94c6e37ba41f8100c384c27e029e843237364c602d30d475e5"
HOME_NAME = "SC Shaker é's home"        # a space, an accent and an apostrophe
OWNER_UI_PORT = 8765
RETRY = "Run the installer again to retry."


# -- helpers -----------------------------------------------------------------

def free_port() -> int:
    """A loopback port nothing listens on (so 'no SC Shaker running there')."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    assert port != OWNER_UI_PORT
    return port


def port_is_free(port: int) -> bool:
    with socket.socket() as s:
        try:
            s.bind(("127.0.0.1", port))
        except OSError:
            return False
    return True


def run(cmd, timeout=900, **kw) -> subprocess.CompletedProcess:
    result = subprocess.run(cmd, capture_output=True, stdin=subprocess.DEVNULL,
                            timeout=timeout, **kw)
    result.out = (result.stdout + result.stderr).decode("oem", "replace")
    # The scripts' own last line (pip writes straight to the inherited stderr).
    lines = result.stdout.decode("oem", "replace").strip().splitlines()
    result.last = lines[-1] if lines else ""
    return result


def powershell(script: Path, *args, timeout=900) -> subprocess.CompletedProcess:
    return run(["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy",
                "Bypass", "-File", str(script), *map(str, args)], timeout=timeout)


def safe_install_args(home: Path, source: Path, *extra) -> list:
    """install.ps1 arguments that keep it away from everything real."""
    return ["-Home", home, "-Source", source, "-NoShortcuts", "-NoStart",
            "-UiPort", free_port(), *extra]


def install(home: Path, source: Path, *extra) -> subprocess.CompletedProcess:
    return powershell(INSTALL_PS1, *safe_install_args(home, source, *extra))


def uninstall(script: Path, *extra, port: int | None = None,
              cwd: Path | None = None) -> subprocess.CompletedProcess:
    return run(["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy",
                "Bypass", "-File", str(script), "-NoShortcuts", "-SkipConnector",
                "-UiPort", str(port or free_port()), *map(str, extra)], timeout=120, cwd=cwd)


def starter(*args, env: dict | None = None) -> subprocess.CompletedProcess:
    """Run Install-SC-Shaker.bat the way a double-click does (cmd /c)."""
    quoted = " ".join(f'"{a}"' for a in [STARTER_BAT, *map(str, args)])
    return run(f'cmd.exe /d /s /c "{quoted}"', env=env)


def dot_source(tmp_path: Path, body: str, **paths: Path) -> subprocess.CompletedProcess:
    """Run PowerShell `body`, which dot-sources the scripts for their functions
    (`. $env:T_INSTALL @i`, `. $env:T_UNINSTALL @u`). Paths reach it in
    $env:T_<NAME>, never in the text. @i and @u are harmless arguments, so a
    script that ran instead of only defining its functions would stop at once:
    a missing -Source, a -Home that is no install, a free -UiPort."""
    safe = tmp_path / "not an install"
    safe.mkdir(exist_ok=True)
    port = free_port()
    preamble = (
        f"$i = @{{ Home = $env:T_SAFE; Source = $env:T_SAFE + '\\none'; NoShortcuts = $true;"
        f" NoStart = $true; UiPort = {port} }};"
        f"$u = @{{ Home = $env:T_SAFE; NoShortcuts = $true; SkipConnector = $true;"
        f" UiPort = {port} }};")
    env = {**os.environ, "T_INSTALL": str(INSTALL_PS1), "T_UNINSTALL": str(UNINSTALL_PS1),
           "T_SAFE": str(safe), **{f"T_{k.upper()}": str(v) for k, v in paths.items()}}
    return run(["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy",
                "Bypass", "-Command", preamble + body], env=env, timeout=60)


def variant(release_zip: Path, where: Path, version: str, requirement: str = "") -> Path:
    """The release unpacked as a folder, with another version number (and
    optionally an extra requirements line)."""
    with zipfile.ZipFile(release_zip) as z:
        z.extractall(where)
    root = where / f"sc-shaker-{VERSION}"
    init = root / "shaker" / "__init__.py"
    init.write_text(init.read_text(encoding="utf8").replace(
        f'__version__ = "{VERSION}"', f'__version__ = "{version}"'), encoding="utf8")
    if requirement:
        with open(root / "shaker" / "requirements.txt", "a", encoding="utf8") as f:
            f.write(f"\n{requirement}\n")
    return where


class FakeShaker:
    """Answers like a running SC Shaker's control page; records /api/quit.

    `state=False`: /api/state fails. `closes=False`: it never quits."""

    def __init__(self, connected: bool = False, state: bool = True, closes: bool = True):
        self.quits: list[tuple[str, bytes]] = []
        fake = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def _json(self, obj):
                body = json.dumps(obj).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                if self.path == "/api/meta":
                    return self._json([{"id": "weapon"}, {"id": "impact"}])
                if self.path == "/api/state" and state:      # the real shape (App.state)
                    return self._json({"game": {"connected": connected, "port": 51666}})
                self.send_error(404)

            def do_POST(self):
                body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                if self.path != "/api/quit":
                    return self.send_error(404)
                fake.quits.append((self.headers.get("Content-Type"), body))
                self._json({"ok": True})
                if closes:
                    threading.Thread(target=fake.server.shutdown, daemon=True).start()

            def log_message(self, *args):
                pass

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.server.server_address[1]
        assert self.port != OWNER_UI_PORT
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *exc):
        self.server.shutdown()
        self.server.server_close()


def install_with_app(home: Path, source: Path, app: FakeShaker, *extra):
    """install.ps1 with the fake app on its UI port and no usable Python package,
    so a run that gets past the running app stops at the Python step."""
    return powershell(INSTALL_PS1, "-Home", home, "-Source", source, "-NoShortcuts",
                      "-NoStart", "-UiPort", app.port,
                      "-PythonPackage", home.parent / "no-such.nupkg", *extra)


def local_open(url: str, data: bytes | None = None, timeout: float = 3.0) -> bytes:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
    with opener.open(req, timeout=timeout) as resp:
        return resp.read()


def names(folder: Path) -> list[str]:
    return sorted(p.name for p in folder.iterdir())


DBOX_CONFIG = "<Configuration><ReceiverPort>61666</ReceiverPort></Configuration>"
DBOX_CERT = b"dbox own certificate"


def fake_dbox(tree: Path) -> Path:
    """A D-BOX LiveMotion folder as HaptiSync Center leaves it (fake files)."""
    c = tree / "LiveMotionConnector"
    c.mkdir(parents=True)
    (c / "dbxLive64.dll").write_bytes(b"not the real dll")
    (c / "LiveMotionConnector.config").write_text(DBOX_CONFIG, encoding="utf8")
    (c / "livemotion.crt").write_bytes(DBOX_CERT)
    return tree


def assert_dbox_back(tree: Path) -> None:
    c = tree / "LiveMotionConnector"
    assert names(c) == ["LiveMotionConnector.config", "dbxLive64.dll", "livemotion.crt"]
    assert (c / "LiveMotionConnector.config").read_text(encoding="utf8") == DBOX_CONFIG
    assert (c / "livemotion.crt").read_bytes() == DBOX_CERT
    assert names(tree / "StarCitizen") == ["dbxLive64.dll"]      # SC Shaker's files gone


def restore_home(root: Path) -> Path:
    """An install folder with a stand-in private Python, the app's code and a
    certificate: what the connector restore's command line needs."""
    home = root / HOME_NAME
    stand_in_python(home)
    code = home / "app" / VERSION
    shutil.copytree(REPO / "shaker", code / "shaker",
                    ignore=shutil.ignore_patterns("__pycache__", "static"))
    (code / "tools").mkdir()
    shutil.copy2(REPO / "tools" / "patch_connector.py", code / "tools")
    (home / "app" / "current.txt").write_text(VERSION, encoding="utf8")
    ensure_cert(home / "data" / "certs")
    return home


# Restore-Connector with its one elevated start replaced by a plain start of
# the same ProcessStartInfo, recorded in $env:T_SEEN.
RESTORE_FOR_REAL = (
    "$u.Remove('SkipConnector'); $u.LiveMotionDir = $env:T_TREE; . $env:T_UNINSTALL @u;"
    "function Start-Elevated($Info) {"
    "  $seen = @($Info.FileName, $Info.Arguments, $Info.WorkingDirectory, $Info.Verb) -join \"`n\";"
    "  [IO.File]::WriteAllText($env:T_SEEN, $seen, [Text.Encoding]::UTF8);"
    "  $Info.UseShellExecute = $false;"
    "  return [System.Diagnostics.Process]::Start($Info) };"
    "Restore-Connector $env:T_HOME")


def restore_for_real(tmp_path: Path, home: Path, tree: Path) -> tuple:
    seen = tmp_path / "seen.txt"
    result = dot_source(tmp_path, RESTORE_FOR_REAL, home=home, tree=tree, seen=seen)
    return result, seen.read_text(encoding="utf-8-sig").split("\n")


# -- fixtures ------------------------------------------------------------------

@pytest.fixture(scope="session")
def release_zip(tmp_path_factory) -> Path:
    """The working tree (committed or not) as GitHub would zip a tag."""
    if shutil.which("git") is None or not (REPO / ".git").exists():
        pytest.skip("needs a git checkout")
    out = tmp_path_factory.mktemp("release") / f"sc-shaker-{VERSION}.zip"
    env = {**os.environ, "GIT_INDEX_FILE": str(out.with_suffix(".index"))}

    def git(*args):
        return subprocess.run(["git", *args], cwd=REPO, env=env, check=True,
                              capture_output=True, text=True).stdout.strip()

    git("add", "-A")                     # into a private index, not the real one
    tree = git("write-tree")
    git("archive", f"--prefix=sc-shaker-{VERSION}/", "--format=zip", "-o", str(out), tree)
    return out


@pytest.fixture(scope="session")
def broken_zip(release_zip) -> Path:
    """The release zip cut off halfway, like an interrupted download."""
    out = release_zip.with_name("broken.zip")
    data = release_zip.read_bytes()
    out.write_bytes(data[: len(data) // 2])
    return out


@pytest.fixture(scope="session")
def python_package(request) -> Path:
    """The pinned NuGet Python package, downloaded once into pytest's cache."""
    path = request.config.cache.mkdir("sc-shaker-nuget") / "python.3.13.17.nupkg"
    if path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest() == NUPKG_SHA256:
        return path
    req = urllib.request.Request(NUPKG_URL, headers={"User-Agent": "sc-shaker/tests"})
    with urllib.request.urlopen(req, timeout=120) as resp:
        data = resp.read()
    assert hashlib.sha256(data).hexdigest() == NUPKG_SHA256
    path.write_bytes(data)
    return path


@pytest.fixture(scope="module")
def installed(release_zip, python_package, tmp_path_factory):
    """One real install, shared by the tests that look at it, in file order."""
    home = tmp_path_factory.mktemp("installed") / HOME_NAME
    result = install(home, release_zip, "-PythonPackage", python_package)
    return SimpleNamespace(home=home, result=result)


def fake_install(root: Path) -> Path:
    """An install folder's shape, without the real Python."""
    home = root / HOME_NAME
    (home / "app" / VERSION / "shaker").mkdir(parents=True)
    (home / "app" / "current.txt").write_text(VERSION, encoding="utf8")
    (home / "python").mkdir()
    (home / "python" / "python.exe").write_bytes(b"")
    (home / "downloads").mkdir()
    (home / "launch.pyw").write_text("", encoding="utf8")
    (home / "shaker.ico").write_bytes(b"")
    (home / "data" / "captures").mkdir(parents=True)
    (home / "data" / "shaker.json").write_text("{}", encoding="utf8")
    shutil.copy(UNINSTALL_PS1, home / "uninstall.ps1")
    return home


# -- quick tests -----------------------------------------------------------------

def test_scripts_are_plain_ascii():
    """Windows PowerShell 5.1 misreads non-ASCII in a script without a BOM."""
    for script in (INSTALL_PS1, UNINSTALL_PS1, STARTER_BAT):
        data = script.read_bytes()
        assert all(b < 128 for b in data), script.name


def test_install_will_not_close_the_app_while_the_game_is_connected(tmp_path, release_zip):
    home = tmp_path / HOME_NAME
    with FakeShaker(connected=True) as app:
        result = install_with_app(home, release_zip, app)
    assert result.returncode == 1, result.out
    assert "Star Citizen is connected to SC Shaker" in result.last
    assert result.last.endswith(RETRY)
    assert app.quits == []
    assert not (home / "python").exists()
    assert not (home / "app" / "current.txt").exists()


def test_install_will_not_close_the_app_when_it_cannot_tell(tmp_path, release_zip):
    with FakeShaker(state=False) as app:
        result = install_with_app(tmp_path / HOME_NAME, release_zip, app)
    assert result.returncode == 1, result.out
    assert "did not say whether Star Citizen is connected" in result.last
    assert app.quits == []


def test_install_closes_the_running_app_first(tmp_path, release_zip):
    with FakeShaker(connected=False) as app:
        result = install_with_app(tmp_path / HOME_NAME, release_zip, app)
    assert app.quits == [("application/json", b"{}")]
    assert result.returncode == 1, result.out          # then on to the Python step
    assert "There is no Python package" in result.last


def test_install_refuses_a_python_package_with_the_wrong_sha256(tmp_path, release_zip):
    home = tmp_path / HOME_NAME
    fake = tmp_path / "python.3.13.17.nupkg"
    with zipfile.ZipFile(fake, "w") as z:
        z.writestr("tools/python.exe", b"not python")
    result = install(home, release_zip, "-PythonPackage", fake)
    assert result.returncode == 1, result.out
    assert "SHA-256" in result.last and result.last.endswith(RETRY)
    assert not (home / "python").exists()
    assert not (home / "python.partial").exists()
    assert fake.is_file()                              # someone else's file: kept


def user_folder() -> Path:
    return Path(os.environ["USERPROFILE"])


@pytest.mark.parametrize("which, says", [
    ("drive", "is a whole drive"),
    ("profile", "is your user folder or holds it"),
    ("above profile", "is your user folder or holds it"),
    ("foreign", "already holds things that are not SC Shaker's (notes.txt)"),
])
def test_install_refuses_a_home_that_is_not_its_own(tmp_path, broken_zip, which, says):
    # The broken zip is a second guard: past the home check it would stop anyway.
    foreign = tmp_path / "Games"
    foreign.mkdir()
    (foreign / "notes.txt").write_text("mine", encoding="utf8")
    home = {"drive": Path(tmp_path.anchor), "profile": user_folder(),
            "above profile": user_folder().parent, "foreign": foreign}[which]
    result = install(home, broken_zip, "-PythonPackage", tmp_path / "no-such.nupkg")
    assert result.returncode == 1, result.out
    assert says in result.last and result.last.endswith(RETRY)
    assert names(foreign) == ["notes.txt"]


def test_install_accepts_a_folder_holding_only_data(tmp_path, broken_zip):
    home = tmp_path / HOME_NAME                     # what a git clone's migration leaves
    (home / "data").mkdir(parents=True)
    (home / "data" / "shaker.json").write_text("{}", encoding="utf8")
    result = install(home, broken_zip, "-PythonPackage", tmp_path / "no-such.nupkg")
    assert result.returncode == 1, result.out
    assert "damaged or incomplete" in result.last   # past the home check
    assert names(home) == ["data"]
    assert (home / "data" / "shaker.json").read_text(encoding="utf8") == "{}"


def test_install_reports_a_broken_zip_in_one_line(tmp_path, broken_zip):
    home = tmp_path / HOME_NAME
    result = install(home, broken_zip, "-PythonPackage", tmp_path / "no-such.nupkg")
    assert result.returncode == 1, result.out
    assert "damaged or incomplete" in result.last and result.last.endswith(RETRY)
    assert not (home / "app" / "current.txt").exists()


def test_uninstall_quits_the_app_and_removes_everything_with_remove_data(tmp_path):
    home = fake_install(tmp_path)
    with FakeShaker() as app:       # started in the install folder, like the shortcut
        result = uninstall(home / "uninstall.ps1", "-RemoveData", port=app.port, cwd=home)
    assert result.returncode == 0, result.out
    assert app.quits == [("application/json", b"{}")]
    assert not home.exists(), names(home)


def test_uninstall_refuses_a_folder_that_is_not_an_install(tmp_path):
    folder = tmp_path / "not an install"          # what a git clone's data leaves
    (folder / "data").mkdir(parents=True)
    (folder / "data" / "shaker.json").write_text("{}", encoding="utf8")
    result = uninstall(UNINSTALL_PS1, "-Home", folder, "-RemoveData")
    assert result.returncode == 1, result.out
    assert "does not look like an SC Shaker install" in result.out
    assert names(folder) == ["data"] and names(folder / "data") == ["shaker.json"]


@pytest.mark.parametrize("left", [["uninstall.ps1"], ["launch.pyw", "uninstall.ps1"]])
def test_uninstall_finishes_one_that_stopped_halfway(tmp_path, left):
    """An uninstall that stopped after removing Python and the app can be run
    again from the shortcut it left."""
    home = fake_install(tmp_path)
    for name in names(home):
        if name not in left + ["data"]:
            shutil.rmtree(home / name) if (home / name).is_dir() else (home / name).unlink()
    result = uninstall(home / "uninstall.ps1", "-RemoveData")
    assert result.returncode == 0, result.out
    assert not home.exists()


@pytest.mark.parametrize("which, says", [
    ("drive", "is a whole drive"),
    ("profile", "is your user folder or holds it"),
    ("foreign", "also holds things that are not SC Shaker's (notes.txt)"),
])
def test_uninstall_refuses_a_home_that_is_not_its_own(tmp_path, which, says):
    home = fake_install(tmp_path)
    (home / "notes.txt").write_text("mine", encoding="utf8")
    before = names(home)
    target = {"drive": Path(tmp_path.anchor), "profile": user_folder(), "foreign": home}[which]
    result = uninstall(home / "uninstall.ps1", "-Home", target, "-RemoveData")
    assert result.returncode == 1, result.out
    assert says in result.last and "nothing was removed" in result.last
    assert names(home) == before


def test_uninstall_removes_nothing_when_the_app_does_not_close(tmp_path):
    home = fake_install(tmp_path)
    before = names(home)
    with FakeShaker(closes=False) as app:
        result = uninstall(home / "uninstall.ps1", "-RemoveData", port=app.port)
    assert len(app.quits) == 1
    assert result.returncode == 1, result.out
    assert "did not close, so nothing was removed" in result.last
    assert names(home) == before


def test_a_failed_connector_restore_stops_the_uninstall(tmp_path):
    """Complete-Restore on a fake process (never an elevated one)."""
    (tmp_path / "ok.json").write_text('{"ok": true, "message": "Connector restored."}')
    (tmp_path / "bad.json").write_text('{"ok": false, "message": "access denied"}')
    out = tmp_path / "outcomes.json"
    result = dot_source(
        tmp_path,
        ". $env:T_UNINSTALL @u;"
        "function New-FakeProcess([bool]$Ends) { $p = New-Object PSObject;"
        "  $p | Add-Member -MemberType NoteProperty -Name Ends -Value $Ends;"
        "  $p | Add-Member -MemberType ScriptMethod -Name WaitForExit -Value { param($ms) $this.Ends };"
        "  return $p };"
        "$outcomes = [ordered]@{};"
        "foreach ($case in @(@('ok', $true), @('bad', $true), @('missing', $true), @('slow', $false))) {"
        "  $file = Join-Path $env:T_DIR ($case[0] + '.json');"
        "  try { Complete-Restore (New-FakeProcess $case[1]) $file *> $null; $outcomes[$case[0]] = 'went on' }"
        "  catch { $outcomes[$case[0]] = $_.Exception.Message } };"
        "[IO.File]::WriteAllText($env:T_OUT, ($outcomes | ConvertTo-Json), [Text.Encoding]::UTF8)",
        dir=tmp_path, out=out)
    assert result.returncode == 0, result.out
    outcomes = json.loads(out.read_text(encoding="utf-8-sig"))
    assert outcomes["ok"] == "went on"
    assert outcomes["bad"] == ("D-BOX's connector could not be put back (access denied), "
                               "so nothing was removed.")
    assert "without a result, so nothing was removed" in outcomes["missing"]
    assert "took more than 120 seconds, so nothing was removed" in outcomes["slow"]


def test_restore_command_line_puts_dbox_back_for_real(tmp_path):
    """The uninstaller's restore, run for real (only not elevated): its
    private Python, arguments and working folder against a fake D-BOX tree."""
    home = restore_home(tmp_path)
    certs = home / "data" / "certs"
    tree = fake_dbox(tmp_path / "LiveMotion")
    assert connector.run_apply(certs, 51666, livemotion=tree)[0]
    result, seen = restore_for_real(tmp_path, home, tree)
    assert result.returncode == 0, result.out
    exe, args, workdir, verb = seen
    assert exe == str(home / "python" / "python.exe") and verb == "runas"
    assert args.startswith(f'-E -s -m shaker.connector restore --cert-dir "{certs}" --result "')
    assert workdir == str(home / "app" / VERSION)
    assert_dbox_back(tree)
    assert "removed SC Shaker's" in result.out


def test_restore_runs_when_only_our_certificate_is_left(tmp_path):
    """No D-BOX originals were kept anywhere (the setup made StarCitizen\\ and
    nothing else changed): SC Shaker's files there are still removed."""
    home = restore_home(tmp_path)
    tree = fake_dbox(tmp_path / "LiveMotion")
    sc = tree / "StarCitizen"
    sc.mkdir()
    (sc / "dbxLive64.dll").write_bytes(b"not the real dll")
    (sc / "LiveMotionConnector.config").write_text("ours", encoding="utf8")
    shutil.copy2(home / "data" / "certs" / "livemotion.crt", sc / "livemotion.crt")
    result, _ = restore_for_real(tmp_path, home, tree)
    assert result.returncode == 0, result.out
    assert_dbox_back(tree)


def test_a_declined_restore_prompt_asks_before_going_on(tmp_path):
    """Windows refusing the restore stops the uninstall unless the user, at
    the window, says to go on. Nobody there: it stops without asking."""
    home = restore_home(tmp_path)
    tree = fake_dbox(tmp_path / "LiveMotion")
    assert connector.run_apply(home / "data" / "certs", 51666, livemotion=tree)[0]
    out = tmp_path / "outcomes.json"
    result = dot_source(
        tmp_path,
        "$u.Remove('SkipConnector'); $u.LiveMotionDir = $env:T_TREE; . $env:T_UNINSTALL @u;"
        "function Start-Elevated($Info) {"
        "  throw (New-Object System.ComponentModel.Win32Exception 1223) };"
        "function Test-CanAsk { return $global:canAsk };"
        "function Read-Host($Prompt) { $global:asked += 1; return $global:answer };"
        "$outcomes = [ordered]@{};"
        "foreach ($case in @(@('yes', $true, 'y'), @('no', $true, ''), @('nobody', $false, 'y'))) {"
        "  $global:canAsk = $case[1]; $global:answer = $case[2]; $global:asked = 0;"
        "  try { Restore-Connector $env:T_HOME *> $null; $what = 'went on' }"
        "  catch { $what = $_.Exception.Message };"
        "  $outcomes[$case[0]] = @($what, $global:asked) };"
        "[IO.File]::WriteAllText($env:T_OUT, ($outcomes | ConvertTo-Json), [Text.Encoding]::UTF8)",
        home=home, tree=tree, out=out)
    assert result.returncode == 0, result.out
    outcomes = json.loads(out.read_text(encoding="utf-8-sig"))
    assert outcomes["yes"] == ["went on", 1]
    stop = outcomes["no"][0]
    assert stop.startswith("Windows did not allow it (") and "nothing was removed" in stop
    assert outcomes["no"][1] == 1
    assert outcomes["nobody"] == [stop, 0]
    assert (tree / "LiveMotionConnector" / "livemotion.crt.sc-api-backup").exists()


def test_install_refuses_a_release_whose_code_has_another_version(tmp_path, release_zip):
    download = tmp_path / "download.zip"
    shutil.copy(release_zip, download)
    out = tmp_path / "zip.json"
    result = dot_source(
        tmp_path,
        ". $env:T_INSTALL @i; Test-Windows; $found = [ordered]@{};"
        f"$found.same = (Get-ZipSource $env:T_ZIP $true '{VERSION}').Version;"
        "try { [void](Get-ZipSource $env:T_ZIP $true '9.9.9'); $found.other = 'went on' }"
        "catch { $found.other = $_.Exception.Message };"
        "$found.kept = Test-Path -LiteralPath $env:T_ZIP;"
        "[IO.File]::WriteAllText($env:T_OUT, ($found | ConvertTo-Json), [Text.Encoding]::UTF8)",
        zip=download, out=out)
    assert result.returncode == 0, result.out
    found = json.loads(out.read_text(encoding="utf-8-sig"))
    assert found["same"] == VERSION
    assert found["other"].startswith(
        f"GitHub's latest release is version 9.9.9, but its code says {VERSION}")
    assert found["kept"] is False                  # the mislabelled download is removed


def test_connector_changed(tmp_path):
    home = restore_home(tmp_path)
    ours = home / "data" / "certs" / "livemotion.crt"
    plain = fake_dbox(tmp_path / "plain")
    backups = fake_dbox(tmp_path / "backups")
    (backups / "LiveMotionConnector" / "livemotion.crt.sc-api-backup").write_bytes(DBOX_CERT)
    cert_only = fake_dbox(tmp_path / "cert only")
    (cert_only / "StarCitizen").mkdir()
    shutil.copy2(ours, cert_only / "StarCitizen" / "livemotion.crt")
    out = tmp_path / "changed.json"
    result = dot_source(
        tmp_path,
        ". $env:T_UNINSTALL @u; $found = [ordered]@{};"
        "foreach ($name in 'plain', 'backups', 'cert only', 'missing') {"
        "  $LiveMotion = Join-Path $env:T_DIR $name;"
        "  $found[$name] = Test-ConnectorChanged $env:T_HOME };"
        "$LiveMotion = Join-Path $env:T_DIR 'cert only';"
        "$found['no certificate'] = Test-ConnectorChanged $env:T_DIR;"
        "[IO.File]::WriteAllText($env:T_OUT, ($found | ConvertTo-Json), [Text.Encoding]::UTF8)",
        home=home, dir=tmp_path, out=out)
    assert result.returncode == 0, result.out
    assert json.loads(out.read_text(encoding="utf-8-sig")) == {
        "plain": False, "backups": True, "cert only": True, "missing": False,
        "no certificate": False}


def test_shortcuts_start_the_launcher_and_the_uninstaller(tmp_path, launch_home):
    home = launch_home(tmp_path / HOME_NAME)
    for name in ("shaker.ico", "uninstall.ps1"):
        (home / name).write_bytes(b"")
    out = tmp_path / "links.json"
    result = dot_source(
        tmp_path,
        ". $env:T_INSTALL @i; New-ShortcutFiles $env:T_HOME $env:T_DESKTOP $env:T_PROGRAMS;"
        "$shell = New-Object -ComObject WScript.Shell; $found = @{};"
        "foreach ($p in Get-ChildItem -LiteralPath $env:T_ROOT -Recurse -Filter *.lnk) {"
        "  $l = $shell.CreateShortcut($p.FullName);"
        "  $found[$p.FullName.Substring($env:T_ROOT.Length + 1)] = @($l.TargetPath,"
        "    $l.Arguments, $l.WorkingDirectory, $l.IconLocation) };"
        "$found.entry = Get-UninstallEntry $env:T_HOME '1.2.3';"
        "[IO.File]::WriteAllText($env:T_OUT, ($found | ConvertTo-Json), [Text.Encoding]::UTF8)",
        home=home, desktop=tmp_path / "links" / "Desktop",
        programs=tmp_path / "links" / "Programs", root=tmp_path / "links", out=out)
    assert result.returncode == 0, result.out
    found = json.loads(out.read_text(encoding="utf-8-sig"))
    start = [str(home / "python" / "pythonw.exe"), f'-E -s "{home / "launch.pyw"}"', str(home),
             f"{home / 'shaker.ico'},0"]
    assert found[r"Desktop\SC Shaker.lnk"] == start
    assert found[r"Programs\SC Shaker\SC Shaker.lnk"] == start
    target, args, _, _ = found[r"Programs\SC Shaker\Uninstall SC Shaker.lnk"]
    assert target.lower().endswith(r"\windowspowershell\v1.0\powershell.exe")
    assert args == f'-NoProfile -ExecutionPolicy Bypass -File "{home / "uninstall.ps1"}"'
    assert found["entry"] == {
        "DisplayName": "SC Shaker", "DisplayVersion": "1.2.3",
        "DisplayIcon": str(home / "shaker.ico"), "InstallLocation": str(home),
        "UninstallString":
            f'powershell.exe -NoProfile -ExecutionPolicy Bypass -File "{home / "uninstall.ps1"}"',
        "URLInfoAbout": "https://github.com/poxin13/sc-shaker"}

    # Opened for real, the shortcut starts the launcher isolated, in the home.
    os.startfile(tmp_path / "links" / "Desktop" / "SC Shaker.lnk")
    started = wait_started(home)
    assert started["argv"] == [] and Path(started["cwd"]) == home
    assert started["ignore_environment"] and started["no_user_site"]


def test_start_shaker_starts_the_launcher_for_real(tmp_path, launch_home):
    home = launch_home(tmp_path / HOME_NAME)
    result = dot_source(tmp_path, ". $env:T_INSTALL @i; Start-Shaker $env:T_HOME", home=home)
    assert result.returncode == 0, result.out
    started = wait_started(home)
    assert started["argv"] == ["--open"] and Path(started["cwd"]) == home
    assert started["ignore_environment"] and started["no_user_site"]
    assert Path(started["executable"]) == home / "python" / "pythonw.exe"


def test_uninstall_removes_only_this_installs_shortcuts(tmp_path):
    home = tmp_path / HOME_NAME
    links = tmp_path / "links"
    result = dot_source(
        tmp_path,
        ". $env:T_INSTALL @i; New-ShortcutFiles $env:T_HOME $env:T_DESKTOP $env:T_PROGRAMS;"
        "New-Folder $env:T_STARTUP;"           # a git clone's own Startup shortcut
        "New-Shortcut (Join-Path $env:T_STARTUP 'SC Shaker.lnk') 'C:\\clone\\run-shaker.bat'"
        " '' 'C:\\clone' '' 'git clone';"
        ". $env:T_UNINSTALL @u;"
        "Remove-ShortcutFiles $env:T_HOME $env:T_DESKTOP $env:T_PROGRAMS $env:T_STARTUP",
        home=home, desktop=links / "Desktop", programs=links / "Programs",
        startup=links / "Startup")
    assert result.returncode == 0, result.out
    assert names(links / "Desktop") == []
    assert names(links / "Programs") == []
    assert names(links / "Startup") == ["SC Shaker.lnk"]


def test_starter_pauses_with_the_message_when_the_install_fails(tmp_path, broken_zip):
    home = tmp_path / HOME_NAME
    result = starter(INSTALL_PS1, *safe_install_args(home, broken_zip))
    assert result.returncode == 1, result.out
    assert RETRY in result.out
    assert "Press any key" in result.out          # the window stays open to read it


def test_starter_downloads_the_installer_it_is_given(tmp_path, broken_zip):
    requests = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            requests.append((self.path, self.headers.get("User-Agent")))
            body = INSTALL_PS1.read_bytes()
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    temp = tmp_path / "temp"
    temp.mkdir()
    try:
        url = f"http://127.0.0.1:{server.server_address[1]}/install.ps1"
        result = starter(url, *safe_install_args(tmp_path / HOME_NAME, broken_zip),
                         env={**os.environ, "TEMP": str(temp)})
    finally:
        server.shutdown()
        server.server_close()
    assert requests == [("/install.ps1", "sc-shaker/installer")]
    assert (temp / "sc-shaker-install.ps1").read_bytes() == INSTALL_PS1.read_bytes()
    assert result.returncode == 1, result.out     # it ran: the broken zip stopped it
    assert "damaged or incomplete" in result.out


# -- slow tests: real installs ------------------------------------------------------

@pytest.mark.slow
def test_install_from_local_zip(installed):
    home, result = installed.home, installed.result
    assert result.returncode == 0, result.out
    assert (home / "python" / "python.exe").is_file()
    assert (home / "app" / "current.txt").read_text(encoding="utf8") == VERSION
    assert (home / "app" / VERSION / "shaker" / "__init__.py").is_file()
    for name in ("launch.pyw", "uninstall.ps1", "shaker.ico"):
        assert (home / name).is_file(), name
    assert not (home / "data").exists()           # the app makes it on first start
    check = run([str(home / "python" / "python.exe"), "-c",
                 "import grpc, numpy, cryptography, sounddevice, pystray"], timeout=120)
    assert check.returncode == 0, check.out


@pytest.mark.slow
def test_install_again_repairs_without_downloading_python(installed, release_zip, tmp_path):
    home = installed.home
    python_exe = home / "python" / "python.exe"
    python_time = python_exe.stat().st_mtime_ns
    (home / "data").mkdir(exist_ok=True)
    (home / "data" / "keep.txt").write_text("mine", encoding="utf8")
    stale = home / "app" / f"{VERSION}.partial"
    (stale / "junk").mkdir(parents=True)
    (home / "app" / "0.0.9" / "shaker").mkdir(parents=True)          # the version before
    (home / "app" / VERSION / "shaker" / "__init__.py").unlink()     # damaged install
    unpacked = tmp_path / "unpacked"                 # a folder with GitHub's top folder
    with zipfile.ZipFile(release_zip) as z:
        z.extractall(unpacked)

    result = install(home, unpacked, "-DboxDll", tmp_path / "no-dbox.dll")

    assert result.returncode == 0, result.out
    assert "Python 3.13.17 is already installed." in result.out
    assert "Unpacking Python" not in result.out
    assert python_exe.stat().st_mtime_ns == python_time
    assert (home / "data" / "keep.txt").read_text(encoding="utf8") == "mine"
    assert not stale.exists()
    assert (home / "app" / VERSION / "shaker" / "__init__.py").is_file()
    assert (home / "app" / "current.txt").read_text(encoding="utf8") == VERSION
    assert set(names(home / "app")) == {VERSION, "0.0.9", "current.txt"}    # previous kept
    assert "D-BOX HaptiSync Center is not installed" in result.out


@pytest.mark.slow
def test_repair_that_cannot_swap_folders_keeps_the_current_version(installed, release_zip):
    home = installed.home
    current = home / "app" / VERSION
    with open(current / "shaker" / "__init__.py", "rb"):     # holds the folder in place
        result = install(home, release_zip)
    assert result.returncode == 1, result.out
    assert "Could not rename" in result.last and result.last.endswith(RETRY)
    assert (home / "app" / "current.txt").read_text(encoding="utf8") == VERSION
    assert (current / "shaker" / "__init__.py").is_file()
    assert (current / "shaker" / "requirements.txt").is_file()
    assert not (home / "app" / f"{VERSION}.partial").exists()
    assert not (home / "app" / f"{VERSION}.old").exists()


@pytest.mark.slow
def test_upgrade_keeps_the_previous_version_only(installed, release_zip, tmp_path):
    home = installed.home
    (home / "app" / "0.0.1" / "shaker").mkdir(parents=True)          # an older one
    newer = f"{VERSION}.1"
    result = install(home, variant(release_zip, tmp_path, newer))
    assert result.returncode == 0, result.out
    assert (home / "app" / "current.txt").read_text(encoding="utf8") == newer
    assert set(names(home / "app")) == {VERSION, newer, "current.txt"}


@pytest.mark.slow
def test_failed_upgrade_leaves_the_current_version(installed, release_zip, tmp_path):
    home = installed.home
    before = (home / "app" / "current.txt").read_text(encoding="utf8")
    broken = f"{VERSION}.2"
    result = install(home, variant(release_zip, tmp_path, broken, "not a requirement!"))
    assert result.returncode == 1, result.out
    assert "Could not install the Python packages" in result.last
    assert result.last.endswith(RETRY)
    assert (home / "app" / "current.txt").read_text(encoding="utf8") == before
    assert not (home / "app" / broken).exists()
    assert not (home / "app" / f"{broken}.partial").exists()


@pytest.mark.slow
def test_installed_app_starts_and_quits(installed):
    home = installed.home
    for port in (8790, 51790):
        assert port_is_free(port), port
    (home / "data").mkdir(exist_ok=True)              # quiet: no sound, no update check
    (home / "data" / "shaker.json").write_text(
        json.dumps({"device": None, "muted": True, "check_updates": False}), encoding="utf8")
    # The shortcut's command line (-E -s: launch.pyw finds the code itself),
    # plus ports away from a copy that may be running.
    proc = subprocess.Popen(
        [str(home / "python" / "pythonw.exe"), "-E", "-s", str(home / "launch.pyw"),
         "--no-tray", "--no-browser", "--ui-port", "8790", "--port", "51790"],
        cwd=home, env={**os.environ, "SC_SHAKER_HOME": str(home)})
    try:
        deadline = time.monotonic() + 60
        while True:
            try:
                checks = json.loads(local_open("http://127.0.0.1:8790/api/checks"))
                break
            except OSError:
                assert proc.poll() is None, (home / "data" / "launch-error.txt").read_text()
                assert time.monotonic() < deadline, "the control page never answered"
                time.sleep(0.5)
        assert len(checks["checks"]) == 6
        assert json.loads(local_open("http://127.0.0.1:8790/api/quit", b"{}")) == {"ok": True}
        assert proc.wait(timeout=20) == 0
    finally:
        if proc.poll() is None:
            proc.kill()


@pytest.mark.slow
def test_installed_connector_setup_and_restore(installed, tmp_path, monkeypatch):
    """Both elevated command lines with the private Python and the installed
    code, run for real (only not elevated) against a fake D-BOX tree."""
    home = installed.home
    code = home / "app" / VERSION
    certs = home / "data" / "certs"
    assert (certs / "livemotion.crt").is_file()       # made by the app's first start
    tree = fake_dbox(tmp_path / "LiveMotion")

    # Set up connector, as the installed app builds it.
    monkeypatch.setattr(connector.sys, "executable", str(home / "python" / "pythonw.exe"))
    monkeypatch.setattr(connector, "CODE_ROOT", code)
    seen = {}

    def run_for_real(exe, params, directory):
        seen.update(exe=exe, params=params, directory=directory)
        subprocess.run(f'"{exe}" {params} --livemotion "{tree}"', cwd=directory, timeout=60)
        return 0
    monkeypatch.setattr(connector, "_shell_execute_runas", run_for_real)
    job = connector.SetupJob()
    job.start(51666, certs, home / "data" / "connector-result.json")
    deadline = time.monotonic() + 60
    while job.state()["running"] and time.monotonic() < deadline:
        time.sleep(0.05)
    assert job.state()["ok"] is True, (job.state(), seen)
    assert seen["exe"] == str(home / "python" / "pythonw.exe")
    assert seen["directory"] == str(code)
    assert connector.status(51666, certs / "livemotion.crt", tree).points_here

    # The uninstaller puts it back.
    result, restore = restore_for_real(tmp_path, home, tree)
    assert result.returncode == 0, result.out
    assert restore[0] == str(home / "python" / "python.exe")
    assert_dbox_back(tree)


@pytest.mark.slow
def test_uninstall_keeps_data(installed):
    home = installed.home
    (home / "data").mkdir(exist_ok=True)
    (home / "data" / "keep.txt").write_text("mine", encoding="utf8")
    result = uninstall(home / "uninstall.ps1", "-KeepData")
    assert result.returncode == 0, result.out
    assert names(home) == ["data"]
    assert (home / "data" / "keep.txt").read_text(encoding="utf8") == "mine"


@pytest.mark.slow
def test_install_recovers(tmp_path, release_zip, broken_zip, python_package):
    """An interrupted download fails cleanly; double-clicking again finishes."""
    home = tmp_path / HOME_NAME
    first = install(home, broken_zip, "-PythonPackage", python_package)
    assert first.returncode == 1, first.out
    assert not (home / "app" / "current.txt").exists()

    again = starter(INSTALL_PS1, *safe_install_args(home, release_zip,
                                                    "-PythonPackage", python_package))
    assert again.returncode == 0, again.out
    assert (home / "app" / "current.txt").read_text(encoding="utf8") == VERSION
    assert "Press any key" not in again.out
