# Easy Install, Setup Checks and Bug Reports Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Let someone install, set up, upgrade, uninstall and report problems with SC Shaker without a terminal, with the app checking and repairing its own setup.

**Architecture:** A thin PowerShell installer fetches a private CPython and a GitHub release into `%LOCALAPPDATA%\SC Shaker`, then starts the app. New focused modules in `shaker/` handle the data folder, certificate, connector status and elevated setup, game discovery, the checklist, the report, updates and Start with Windows; `App` and `web.py` expose them, and the control page shows them at the top.

**Tech Stack:** Python 3.13 (official NuGet CPython), grpcio, `cryptography`, ctypes (ShellExecuteExW, Toolhelp32), Windows PowerShell 5.1, pytest, plain HTML/JS page.

**Spec:** `docs/superpowers/specs/2026-12-04-easy-install-design.md`

## Global Constraints

- Windows 10/11 x64; Windows PowerShell 5.1 only; never rely on winget.
- Private Python: NuGet `python` **3.13.17**, `https://api.nuget.org/v3-flatcontainer/python/3.13.17/python.3.13.17.nupkg`, SHA-256 `dce409744b088f94c6e37ba41f8100c384c27e029e843237364c602d30d475e5`; the `tools/` folder of the package is the Python (it already contains pip; no tkinter, which nothing needs).
- Install home: `%SC_SHAKER_HOME%` if set, else `%LOCALAPPDATA%\SC Shaker`. Layout: `python\`, `app\<version>\`, `app\current.txt`, `launch.pyw`, `data\`, `uninstall.ps1`, `shaker.ico`.
- One data folder for every way of running: `<home>\data` (settings, `certs\`, `captures\`, `shaker.log`, `update.json`, `connector-result.json`).
- Certificate identity: CN `LiveMotionComm`; SANs IP `127.0.0.1`, DNS `localhost`, DNS `LiveMotionComm`; basicConstraints CA true (critical); keyUsage digitalSignature, keyEncipherment, keyCertSign; extendedKeyUsage serverAuth; RSA 2048; 3650 days.
- Connector: `C:\ProgramData\D-BOX\Gaming\LiveMotion\`; patch folders `LiveMotionConnector` and `StarCitizen`; host `127.0.0.1`, port = the app's game port (default 51666), CN `LiveMotionComm`.
- Game reads allowed, for checks and the report only: `Game.log` lines containing `DBOX`, `build_manifest.id`, and whether a process named `StarCitizen.exe` exists (name only, no handle). Nothing else from the game folder or process.
- Network: only GitHub (`api.github.com/repos/poxin13/sc-shaker/releases/latest`, release downloads) and the NuGet URL above. User-Agent `sc-shaker/<version>`. No telemetry.
- No administrator rights except the connector setup and restore, always through a visible UAC prompt.
- Upstream `scapi/` and `tools/` stay unchanged (wrap or import them); `.github/workflows/build.yml` is the one exception (trigger only).
- Effects keep using D-BOX data only.
- No mention of the assistant used to build this, in files, commits or docs; no Co-Authored-By lines.
- Version for the first release: `0.2.0`; tags `v0.2.0`; releases are drafts the owner publishes.
- Keep the PolyForm Noncommercial licence and its Required Notice.

## Review Focus

1. **A Windows user name with spaces or accents** (`C:\Users\José Smith`): installer, launcher, shortcuts and elevated helper must quote every path, and the report must scrub the name. Tests in Tasks 6 and 9.
2. **Interrupted install or update** (no internet halfway, a killed download): re-running the installer must finish cleanly, and `current.txt` must only change after the new version is fully in place. Tests in Tasks 7 and 9.
3. **D-BOX installed after SC Shaker**, or a D-BOX update resetting the connector while the app runs: checks must notice without an app restart. Test in Task 3.
4. **UAC declined, or the elevated helper failing**: the page must show a clear message and never stay stuck on "setting up". Test in Task 3.
5. **A short or common Windows user name** (`bob`, `pc`): scrubbing must not mangle ordinary words. Test in Task 6.

## Working setup

- Work on a branch `easy-install`, in a git worktree outside the owner's running copy (the owner's app runs from the main working tree; it must keep running old code until they restart it). Windows long paths are disabled: keep the worktree path short.
- First commit, on `main` before branching: the pending tuning-tone and recording-delete changes already in the working tree (`shaker/app.py`, `engine.py`, `settings.py`, `static/index.html`, `web.py`, `docs/SHAKER.md`, `.github/README.md`, `docs/control-page.png`), message `Tuning tone with band strip; delete recordings`.
- Tests: `python -m pytest tests -q` in a venv with `shaker/requirements.txt` and `requirements-dev.txt` installed. Every test that touches the install home uses `SC_SHAKER_HOME` pointed at `tmp_path` (the development host virtualises `%LOCALAPPDATA%`).
- The existing checks keep passing after every task: the simulated game run (`tools/fake_game.py` against a private copy) fires every effect.

---

### Task 1: Data folder, install kind and migration

**Files:**
- Create: `shaker/home.py`, `tests/conftest.py`, `tests/test_home.py`, `requirements-dev.txt` (`pytest>=8`)
- Modify: `shaker/__main__.py` (data root), `shaker/app.py:52-56` (default root), `.gitignore` (nothing new needed; `*.log`, `captures/` already ignored)

**Interfaces:**
- Produces: `CODE_ROOT: Path` (repo/app folder: `Path(__file__).resolve().parent.parent`); `install_home() -> Path`; `data_dir(home: Path | None = None) -> Path` (creates it); `install_kind(code_root: Path = CODE_ROOT) -> str` returning `"installer"` (code_root is `<home>\app\<version>` and `<home>\launch.pyw` exists), `"git"` (`code_root/.git` exists), else `"folder"`; `migrate_legacy(code_root: Path, data: Path) -> list[str]` (names moved).

- [ ] **Step 1: Write the failing tests** in `tests/test_home.py`:
  - `test_home_honours_env`: with `SC_SHAKER_HOME=tmp_path`, `install_home() == tmp_path` and `data_dir() == tmp_path / "data"` exists.
  - `test_install_kind`: a `tmp/app/0.2.0` folder with `tmp/launch.pyw` → `"installer"`; a folder with `.git/` → `"git"`; a plain folder → `"folder"`.
  - `test_migrate_moves_old_files`: code root with `shaker.json`, `certs/livemotion.crt`, `certs/livemotion.key`, `captures/a.jsonl`, `shaker.log`; after `migrate_legacy`, all exist under `data`, are gone from the code root, cert bytes identical, return value lists the four names.
  - `test_migrate_skips_when_data_has_settings`: `data/shaker.json` already present → returns `[]`, code root untouched.
  - `test_migrate_nothing_to_move`: empty code root → `[]`.
- [ ] **Step 2: Run** `python -m pytest tests/test_home.py -q` — expect FAIL (no module `shaker.home`).
- [ ] **Step 3: Implement `shaker/home.py`.** Move with `shutil.move` (handles different drives). `install_home` uses `os.environ["LOCALAPPDATA"]`.
- [ ] **Step 4: Wire it in.** `__main__.main`: `root = data_dir()`, then `migrate_legacy(CODE_ROOT, root)` and log what moved, before logging is pointed at `root / "shaker.log"` (migrate first, then open the log). `App.__init__`: `self.root = root or data_dir()`; keep `scapi.data_root` untouched.
- [ ] **Step 5: Run** all tests — PASS; run the simulated game check — every effect fires.
- [ ] **Step 6: Commit** `Keep settings, recordings and certificate in one data folder`.

### Task 2: Certificate created by the app

**Files:**
- Create: `shaker/cert.py`, `tests/test_cert.py`
- Modify: `shaker/requirements.txt` (becomes the full runtime list: add `grpcio>=1.60`, `protobuf>=4.25`, `cryptography>=42`), `shaker/app.py` (start_game_server: no make_cert message), `shaker/__main__.py` (call before starting the server)

**Interfaces:**
- Produces: `CN = "LiveMotionComm"`; `ensure_cert(certs: Path) -> bool` (True if it created `livemotion.crt` + `livemotion.key`, False if both already existed; never overwrites).

- [ ] **Step 1: Write the failing tests:**
  - `test_creates_identity`: `ensure_cert(tmp)` is True; load the crt with `cryptography.x509`: subject CN `LiveMotionComm`; SAN contains `IPAddress(127.0.0.1)`, `DNSName("localhost")`, `DNSName("LiveMotionComm")`; basicConstraints `ca is True` and critical; extendedKeyUsage contains serverAuth; public key size 2048; `not_valid_after - not_valid_before` ≥ 3649 days.
  - `test_does_not_overwrite`: second call returns False and both files' bytes are unchanged.
  - `test_grpc_accepts_it`: `scapi.server.build_credentials(crt, key)` does not raise.
- [ ] **Step 2: Run** — FAIL.
- [ ] **Step 3: Implement `ensure_cert`** with `cryptography` (self-signed, subject also carries C=CA, ST=Quebec, L=Longueuil, O=D-BOX Technologies like `make_cert.sh`; key written unencrypted PEM, PKCS8).
- [ ] **Step 4:** In `__main__`, call `ensure_cert(root / "certs")` before `start_game_server`; log when created. In `start_game_server`, a missing cert now says "No certificate: the app could not create one in <folder>" (only reachable if writing failed).
- [ ] **Step 5: Run** tests and the simulated game check (it uses its own certs folder; make sure it still passes) — PASS.
- [ ] **Step 6: Commit** `Create the TLS certificate on first start`.

### Task 3: Connector status and one-click setup

**Files:**
- Create: `shaker/connector.py`, `tests/test_connector.py`
- Modify: `shaker/app.py` (a `SetupJob` instance), `shaker/web.py` (`POST /api/connector/setup`)

**Interfaces:**
- Consumes: `tools/patch_connector.py` loaded by path with `importlib.util.spec_from_file_location` (module globals `LIVEMOTION`, `CONNECTOR`, `OUR_CERT`, `GENUINE_DLL_SHA`, functions `apply`, `restore`, `config_xml`).
- Produces:
  - `LIVEMOTION = Path(r"C:\ProgramData\D-BOX\Gaming\LiveMotion")`, `FOLDERS = ("LiveMotionConnector", "StarCitizen")`
  - `@dataclass FolderStatus(name: str, exists: bool, host: str | None, port: int | None, cn: str | None, cert_matches: bool)` with `def ok(self, port: int) -> bool`
  - `@dataclass ConnectorStatus(installed: bool, dll_genuine: bool | None, folders: list[FolderStatus], points_here: bool)`
  - `status(port: int, cert: Path, livemotion: Path = LIVEMOTION) -> ConnectorStatus` — `installed` = `LiveMotionConnector/dbxLive64.dll` exists; `dll_genuine` None if not installed.
  - `run_apply(cert_dir: Path, port: int, livemotion: Path | None = None) -> tuple[bool, str]` and `run_restore(livemotion: Path | None = None) -> tuple[bool, str]` (captured stdout as the message).
  - `main(argv: list[str] | None = None) -> int` — elevated entry: `python -m shaker.connector apply --port N --cert-dir D --result R` or `restore --result R`; writes `{"ok": bool, "message": str}` to R.
  - `class SetupJob` with `start(port: int, cert_dir: Path, result: Path) -> None` and `state() -> dict` = `{"running": bool, "ok": bool | None, "message": str}`. Launches `<python dir>\pythonw.exe -m shaker.connector apply ...` through `ShellExecuteExW` with verb `runas`, `lpDirectory = CODE_ROOT`, `SEE_MASK_NOCLOSEPROCESS`, waits on the process handle in a thread (timeout 120 s). Error 1223 (cancelled) → message "Windows did not allow it. Press Set up connector again and choose Yes."

- [ ] **Step 1: Write the failing tests** (all on a fake tree in `tmp_path`):
  - `test_not_installed`: empty tree → `installed False`, `points_here False`, `dll_genuine None`.
  - `test_points_here_after_apply`: create `LiveMotionConnector/dbxLive64.dll` (dummy bytes) and D-BOX-style config + cert; `run_apply(certs, 51666, livemotion=tree)` → ok; `status(51666, certs/"livemotion.crt", tree).points_here is True`; both folders `ok(51666)`; `dll_genuine is False` (dummy bytes).
  - `test_wrong_port_and_cert_mismatch`: after apply, rewrite one config's port to 61666 → `points_here False`; restore it, replace one `livemotion.crt` with other bytes → `points_here False` and that folder's `cert_matches False`.
  - `test_dbox_installed_later`: `status` before the DLL exists → not installed; create it → next `status` call → installed (no caching).
  - `test_helper_writes_result`: `main(["apply", "--port", "51666", "--cert-dir", str(certs), "--result", str(res), "--livemotion", str(tree)])` returns 0 and `res` holds `{"ok": true, ...}`; with no DLL in the tree → returns non-zero and `{"ok": false, "message": <non-empty>}`.
  - `test_setup_job_reports_cancel`: monkeypatch the ShellExecute call to return the cancel error → after `start`, `state()` = not running, `ok False`, message mentions "Windows did not allow it".
  - `test_setup_job_helper_crash`: monkeypatch so the process ends without writing the result file → `state()` not running, `ok False`, message says the setup stopped without a result.
- [ ] **Step 2: Run** — FAIL.
- [ ] **Step 3: Implement `shaker/connector.py`.** `--livemotion` is a hidden test-only option; `run_apply` sets the loaded module's `LIVEMOTION`, `CONNECTOR` and `OUR_CERT` before calling `apply(["StarCitizen"], "127.0.0.1", port, "LiveMotionComm")`.
- [ ] **Step 4:** `App.connector_setup()` starts the job with `self.game_port`, `self.root / "certs"`, `self.root / "connector-result.json"`; `POST /api/connector/setup` → `{"ok": True}` (or `{"ok": False, "error": "already running"}`).
- [ ] **Step 5: Run** tests — PASS.
- [ ] **Step 6: Commit** `Check the D-BOX connector and set it up from the page`.

### Task 4: Finding the game, its branch and its D-BOX lines

**Files:**
- Create: `shaker/gamecheck.py`, `tests/test_gamecheck.py`, `tests/data/launcher.log` (a few lines with JSON-escaped library paths, no personal data)

**Interfaces:**
- Produces:
  - `CHANNELS = ("LIVE", "PTU", "EPTU", "TECH-PREVIEW", "HOTFIX")`, `DEFAULT_ROOT = Path(r"C:\Program Files\Roberts Space Industries\StarCitizen")`
  - `launcher_roots(logs_dir: Path | None = None) -> list[Path]` — `StarCitizen` folders named in `%APPDATA%\rsilauncher\logs\*.log` (paths appear JSON-escaped, e.g. `F:\\StarCitizen\\`), de-duplicated, existing only.
  - `@dataclass Channel(name: str, folder: Path, branch: str | None, build: str | None)`; `build` = `RequestedP4ChangeNum` from `build_manifest.id` (`{"Data": {...}}`), `branch` = `Branch`.
  - `find_channels(roots: list[Path] | None = None) -> list[Channel]` — default roots = `[DEFAULT_ROOT] + launcher_roots()`; a channel counts if `Game.log` or `build_manifest.id` exists.
  - `dbox_lines(game_log: Path, last: int = 5) -> list[str]` — lines containing `DBOX`, newest last; missing file → `[]`.
  - `last_dbox_setup(game_log: Path) -> float | None` — epoch seconds of the newest line containing `<DBOX Initialized>`, from its `<YYYY-MM-DDTHH:MM:SS.mmmZ>` prefix (UTC).
  - `game_running(name: str = "StarCitizen.exe") -> bool` — Toolhelp32 snapshot of process names (`CreateToolhelp32Snapshot`, `Process32FirstW/NextW`); compares names case-insensitively; opens no process.
  - `class GameWatch` with `snapshot() -> dict` = `{"channels": list[Channel], "running": bool, "last_dbox": float | None, "last_dbox_channel": str | None}`; rescans the file system at most every 30 s and `game_running` at most every 3 s.

- [ ] **Step 1: Write the failing tests:**
  - `test_launcher_roots_parses_escaped_paths`: the sample log names `X:\\Games\\StarCitizen\\` (point it at a `tmp_path` folder via a placeholder replaced in the test) → that folder returned once.
  - `test_find_channels`: tmp root with `LIVE/build_manifest.id` (`{"Data": {"Branch": "sc-alpha-4.10.0", "RequestedP4ChangeNum": "13220821"}}`) and `PTU/Game.log` → two channels; LIVE has that branch and build; PTU has `None`s.
  - `test_dbox_lines_and_time`: a `Game.log` with unrelated lines and two `<2026-12-04T03:08:02.989Z> [Notice] <DBOX Initialized> DBOX successfully initialized [Team_GameServices][Haptic]` lines → `dbox_lines` returns both in order; `last_dbox_setup` equals `datetime(2026,12,4,3,8,2,989000,tzinfo=UTC).timestamp()` for the newer one.
  - `test_missing_and_garbled`: missing file → `[]` and `None`; a DBOX line without a timestamp → counted in `dbox_lines`, ignored by `last_dbox_setup`.
  - `test_game_running`: the current interpreter's image name (`Path(sys.executable).name`) → True; `"no-such-process-1234.exe"` → False.
- [ ] **Step 2: Run** — FAIL.
- [ ] **Step 3: Implement.** Read `Game.log` with `errors="replace"` (the game may hold it open; Python's shared-read open works).
- [ ] **Step 4: Run** — PASS.
- [ ] **Step 5: Commit** `Find the game's channels, build and D-BOX log lines`.

### Task 5: The setup checklist on the page

**Files:**
- Create: `shaker/checks.py`, `tests/test_checks.py`
- Modify: `shaker/app.py` (`checks()`; record `started_wall`), `shaker/web.py` (`GET /api/checks`), `shaker/static/index.html` (checklist block between the header and the trace)

**Interfaces:**
- Consumes: `ConnectorStatus` (Task 3), `GameWatch.snapshot()` and `Channel` (Task 4), `SetupJob.state()` (Task 3).
- Produces:
  - `@dataclass CheckInputs(connector: ConnectorStatus, port: int | None, port_error: str | None, audio: dict, connected: bool, game_running: bool, app_started: float, last_dbox: float | None, last_event: float | None, channel: Channel | None)` (times are epoch seconds; `audio` is `AudioOutput.status()`)
  - `evaluate(i: CheckInputs) -> list[dict]`, each `{"id": str, "state": "ok" | "warn" | "fail", "title": str, "detail": str, "fix": str | None}`; ids in order `dbox`, `connector`, `dll`, `port`, `sound`, `game`; fixes `"open_dbox"`, `"setup_connector"`, `"choose_device"` or None.
  - `App.checks() -> dict` = `{"checks": [...], "ok": bool (no "fail"), "setup": SetupJob.state()}`; `GET /api/checks` returns it (Task 7 and 8 add keys).

- [ ] **Step 1: Write the failing tests** for `evaluate` (build inputs with a helper):
  - all good and connected with channel LIVE/`sc-alpha-4.10.0` → every state `ok`, game detail contains `LIVE` and `sc-alpha-4.10.0`.
  - not installed → `dbox` fail with fix `open_dbox`; `connector` not shown as fixable (`fix None`, detail says to install D-BOX first).
  - installed, not pointing here → `connector` fail, fix `setup_connector`.
  - `dll_genuine False` → `dll` warn, never fail.
  - `port_error` set → `port` fail with that text in detail.
  - audio `device None` → `sound` fail, fix `choose_device`; audio error → fail with the error.
  - not connected, game not running → `game` warn, detail says to start the game.
  - not connected, game running, no D-BOX setup since app start → detail says it connects the next time the game sets up D-BOX and that restarting the game is the sure way.
  - not connected, game running, `last_dbox > app_started` and (`last_event` None or older than `last_dbox`) → `game` fail, detail says the game tried to connect but could not reach the app and points at the connector check.
- [ ] **Step 2: Run** — FAIL.
- [ ] **Step 3: Implement `evaluate`** (plain-language copy, no jargon; the page shows `title` bold and `detail` beneath).
- [ ] **Step 4: Wire `App.checks()`** (connector `status` every call is cheap; `GameWatch` caches) and the endpoint. `last_event` as epoch = `time.time() - (time.monotonic() - sink.last_event)` when `sink.last_event` is set.
- [ ] **Step 5: Page.** Poll `/api/checks` every 2 s. All ok → one line "Setup looks good." Otherwise a list: each item's title, detail and its fix button ("Set up connector" posts `/api/connector/setup` and shows "Waiting for you to accept the Windows prompt…" while `setup.running`; "Get D-BOX HaptiSync Center" opens D-BOX's download page in a new tab; "Choose a sound card" scrolls to Output). Show `setup.message` after a run. Old app without `/api/checks` (404) → hide the block.
- [ ] **Step 6: Run** tests; open the page on a private copy with a fake connector tree (test-only `SC_SHAKER_LIVEMOTION` env override read by `App`) and check the three states render: not installed, not pointing here, all good.
- [ ] **Step 7: Commit** `Show a setup checklist with fixes on the control page`.

### Task 6: Copy report

**Files:**
- Create: `shaker/report.py`, `tests/test_report.py`
- Modify: `shaker/app.py` (`report() -> str`), `shaker/web.py` (`GET /api/report`), `shaker/tray.py` (menu item "Copy report for a bug report"), `shaker/static/index.html` (button in the checklist block)

**Interfaces:**
- Consumes: `App.checks()`, `App.state()`, `GameWatch.snapshot()`, `connector.status`, `install_kind`, `shaker.__version__`.
- Produces: `scrub(text: str, user: str | None = None, computer: str | None = None) -> str` (defaults from `USERNAME` / `COMPUTERNAME`); `collect_facts(app) -> dict`; `build_report(facts: dict) -> str` (Markdown; sections: Version and install, Setup checks, Connector, Game connections, Events seen, Sound, Settings, Game channels, Recent log).

- [ ] **Step 1: Write the failing tests:**
  - `test_scrub_paths`: `C:\Users\José Smith\AppData\x` and `C:/Users/josé smith/x` → `%USERPROFILE%\AppData\x` and `%USERPROFILE%/x`.
  - `test_scrub_short_name`: user `bob`, text `C:\Users\bob\a and bobsled` → path scrubbed, `bobsled` untouched; standalone word `bob` → `<user>`. User `pc` (2 letters) → only paths scrubbed.
  - `test_scrub_computer`: computer `DESKTOP-ABC123` anywhere → `<computer>`.
  - `test_build_report_sections`: a facts dict with two connections, three channels, 80 log lines including `REGISTER_EVENT {...long...}` → report contains each section heading, the last 60 log lines only, `REGISTER_EVENT` lines shortened to ≤ 120 characters, and the channel lines `LIVE sc-alpha-4.10.0 (13220821)`.
  - `test_report_never_contains_user`: build from facts containing the user's name in paths and log lines → name absent.
- [ ] **Step 2: Run** — FAIL.
- [ ] **Step 3: Implement.** Version section: `shaker.__version__`, `install_kind()`, `platform.platform()`, `platform.python_version()`. Connections come from `shaker.log` lines `INITIALIZE appKey=... appVersion=...` and `stream OPEN/CLOSED`; events seen from `App.state()["seen"]`; settings: band, centre, master, muted, device.
- [ ] **Step 4: Wire** the endpoint (`{"text": str}`), the tray item (copies via `clip.exe` with UTF-16LE input and `CREATE_NO_WINDOW`, then a tray notification "Report copied. Paste it into your GitHub issue."), and the page button (writes to the clipboard, shows the text in a read-only box with "Copied" and a link to `https://github.com/poxin13/sc-shaker/issues/new?template=bug_report.md`).
- [ ] **Step 5: Run** — PASS; check the page button on a private copy.
- [ ] **Step 6: Commit** `Add a copyable report for bug reports`.

### Task 7: Updates and the launcher

**Files:**
- Create: `shaker/updates.py`, `installer/launch.pyw`, `tests/test_updates.py`
- Modify: `shaker/settings.py` (`"check_updates": True` default, validated as bool), `shaker/app.py`, `shaker/web.py` (`POST /api/update/check`, `POST /api/update/apply`), `shaker/__init__.py` (`__version__ = "0.2.0"`), `shaker/static/index.html` (update line in the checklist block; an "App" section with version and the check-for-updates switch)

**Interfaces:**
- Consumes: `install_home`, `install_kind`, `CODE_ROOT` (Task 1).
- Produces:
  - `REPO = "poxin13/sc-shaker"`; `@dataclass Release(version: str, tag: str, notes_url: str, zip_url: str)` with `zip_url = f"https://github.com/{REPO}/archive/refs/tags/{tag}.zip"`.
  - `parse_version(s: str) -> tuple[int, ...] | None` (accepts `v0.2.0`, `0.2.0`; else None); `is_newer(candidate: str, current: str) -> bool`.
  - `fetch_latest(timeout: float = 10.0) -> Release | None` (None on any error).
  - `class UpdateChecker(data: Path, current: str, fetch=fetch_latest, now=time.time)` with `maybe_check(enabled: bool) -> None` (at most once per 24 h, remembered in `data/update.json`) and property `available -> Release | None`.
  - `apply_update(release: Release, home: Path, *, download=..., install_requirements=..., launch=...) -> None` — downloads to `home/downloads`, extracts into `home/app/<version>.partial`, runs `install_requirements(python_exe, app_dir)`, renames to `home/app/<version>`, writes `current.txt` last, keeps only the newest previous version, then `launch(home, after_pid=os.getpid())`. Any exception before `current.txt` leaves the old version current and removes the partial folder.
  - `installer/launch.pyw`: reads `<its folder>/app/current.txt`, `--after-pid N` waits (≤ 20 s) for that process to end, sets `SC_SHAKER_HOME` to its folder, `chdir` + `sys.path` to the version folder, calls `shaker.__main__.main(remaining_args)`.
  - `App.checks()` gains `"update": {"current": str, "available": {"version", "notes_url"} | None, "install": str, "can_apply": bool, "reason": str | None}`; `can_apply` False while connected ("Close Star Citizen first…") or when `install != "installer"` ("Running from a git clone: update with git pull").

- [ ] **Step 1: Write the failing tests:**
  - `test_versions`: `is_newer("v0.10.0", "0.9.1")`, not `is_newer("v0.2.0", "0.2.0")`, not `is_newer("garbage", "0.2.0")`.
  - `test_checker_daily`: a counting fake fetch; first `maybe_check(True)` calls it, a second within 24 h does not, after advancing `now` 25 h it does; `maybe_check(False)` never calls.
  - `test_checker_survives_offline`: fetch returns None → `available is None`, no exception, retry after 24 h.
  - `test_apply_update_layout`: a local zip shaped like GitHub's (`sc-shaker-0.3.0/shaker/__init__.py` ...), fake download copying it, fake install recording its call, fake launch → `app/0.3.0/shaker/__init__.py` exists, `current.txt == "0.3.0"`, launch called with `after_pid`, older-than-previous versions removed, previous kept.
  - `test_apply_update_failure_keeps_current`: install fake raises → `current.txt` unchanged, no `0.3.0` or `.partial` folder left.
- [ ] **Step 2: Run** — FAIL.
- [ ] **Step 3: Implement** (`urllib.request` with User-Agent `sc-shaker/<version>`; pip run with the private `python.exe` next to `sys.executable`, `-m pip install --disable-pip-version-check -r shaker/requirements.txt`, `CREATE_NO_WINDOW`).
- [ ] **Step 4: Wire:** checker thread in `App.start()` (check at start and every 6 h, honouring the setting); `POST /api/update/check` forces a check; `POST /api/update/apply` runs `apply_update` in a thread, then stops the app (`app.stop()` and the tray icon) so the launcher can start the new one. The page shows "Version X is available — Release notes — Update now" (button disabled with `reason` when `can_apply` is False).
- [ ] **Step 5: Run** tests — PASS.
- [ ] **Step 6: Commit** `Check for new releases and update in place`.

### Task 8: Start with Windows, settings export and import, quit

**Files:**
- Create: `shaker/startup.py`, `tests/test_startup.py`
- Modify: `shaker/web.py` (`POST /api/startup {"on": bool}`, `POST /api/quit`), `shaker/app.py`, `shaker/static/index.html` ("App" section: Start with Windows switch, Export settings, Import settings), `shaker/tray.py` (quit hook used by `/api/quit`)

**Interfaces:**
- Consumes: `install_kind`, `install_home`, `CODE_ROOT`.
- Produces: `LINK_NAME = "SC Shaker.lnk"`; `startup_folder() -> Path` (`%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup`); `launch_target(code_root: Path, home: Path) -> tuple[Path, str, Path]` (installer: `<home>\python\pythonw.exe`, `"<home>\launch.pyw"` quoted, workdir home; otherwise `<code_root>\run-shaker.bat`, `""`, code_root); `is_enabled(folder: Path | None = None) -> bool`; `set_enabled(on: bool, folder: Path | None = None) -> None` (creates the shortcut through PowerShell's `WScript.Shell` COM with `CREATE_NO_WINDOW`, minimised window, the app icon; removes it when off). `App.checks()` gains `"startup": bool`.

- [ ] **Step 1: Write the failing tests:**
  - `test_launch_target`: installer layout → pythonw + quoted launch.pyw (a home path with a space and `é`); git layout → run-shaker.bat.
  - `test_startup_round_trip`: `set_enabled(True, folder=tmp)` → `tmp/"SC Shaker.lnk"` exists and `is_enabled(tmp)`; `set_enabled(False, folder=tmp)` → gone.
- [ ] **Step 2: Run** — FAIL.
- [ ] **Step 3: Implement**; `/api/quit` answers then stops the app from a short timer (so the reply gets out).
- [ ] **Step 4: Page.** Switch "Start SC Shaker with Windows" (off by default, reflects `startup`). "Export settings" downloads the current settings as `shaker.json` (from `state.settings`, client-side). "Import settings" opens a file picker, parses JSON, posts it to `/api/settings`, then reports "Settings imported" or "That file is not a SC Shaker settings file".
- [ ] **Step 5: Run** tests — PASS; on a private copy, export then import a modified file and see the faders move.
- [ ] **Step 6: Commit** `Start with Windows, settings export and import`.

### Task 9: Installer, uninstaller and the double-click starter

**Files:**
- Create: `installer/install.ps1`, `installer/uninstall.ps1`, `installer/Install-SC-Shaker.bat`, `tests/test_installer.py` (runs PowerShell; skipped off Windows)

**Interfaces:**
- Consumes: `installer/launch.pyw` (Task 7), `shaker/requirements.txt` (Task 2), `POST /api/quit` (Task 8), `python -m shaker.connector restore` (Task 3).
- Produces:
  - `install.ps1 [-Home <path>] [-Source <zip or folder>] [-NoShortcuts] [-NoStart]` — `-Home` default `$env:SC_SHAKER_HOME` or `$env:LOCALAPPDATA\SC Shaker`; `-Source` skips the GitHub lookup (version read from `shaker/__init__.py`); `-NoShortcuts` also skips the Apps & features entry. Steps and messages per the spec's Installer section. Python: download the pinned nupkg, check SHA-256, extract `tools/*` to `python\` with `System.IO.Compression.ZipFile`; skip if `python\python.exe -V` already prints `3.13.17`. App: extract to `app\<version>.partial`, `python.exe -m pip install -r shaker\requirements.txt`, rename, write `current.txt` last; copy `installer\launch.pyw` and `installer\uninstall.ps1` to home and the icon to `shaker.ico`. Shortcuts: Desktop + Start Menu `SC Shaker` (`pythonw.exe "<home>\launch.pyw"`), Start Menu `Uninstall SC Shaker`; HKCU `...\Uninstall\SCShaker` (DisplayName `SC Shaker`, DisplayVersion, DisplayIcon, UninstallString, URLInfoAbout `https://github.com/poxin13/sc-shaker`, NoModify/NoRepair 1). D-BOX missing → message plus `Start-Process` of D-BOX's download page. Ends by starting the launcher unless `-NoStart`. Every failure: one line saying what went wrong and "Run the installer again to retry", exit code 1.
  - `uninstall.ps1 [-Home <path>] [-KeepData] [-RemoveData]` — posts `/api/quit` (ignored if not running), waits ≤ 10 s; runs `python\python.exe -m shaker.connector restore --result <tmp>` with `Start-Process -Verb RunAs -Wait` (from the current app folder); removes shortcuts (Desktop, Start Menu, Startup), the HKCU entry, `app\`, `python\`, `downloads\`, `launch.pyw`, `shaker.ico`; asks "Keep your settings and recordings? (Y/n)" unless a switch says; removes `data\` only on No / `-RemoveData`.
  - `Install-SC-Shaker.bat` — downloads `https://github.com/poxin13/sc-shaker/releases/latest/download/install.ps1` to `%TEMP%` and runs it with `powershell -NoProfile -ExecutionPolicy Bypass -File`; on failure, pauses with the message.

- [ ] **Step 1: Write the failing test** `test_install_from_local_zip`: `git archive` of the working tree to a zip; run `install.ps1 -Home <tmp with a space and é> -Source <zip> -NoShortcuts -NoStart`; assert exit 0, `python/python.exe` exists, `app/current.txt == "0.2.0"`, `app/0.2.0/shaker/__init__.py`, `launch.pyw`, `uninstall.ps1`, and `python.exe -c "import grpc, numpy, cryptography, sounddevice, pystray"` succeeds. Mark it `slow` (downloads 15 MB once; cache the nupkg in a pytest cache dir via `-PythonPackage <path>` hidden parameter).
- [ ] **Step 2: Run** — FAIL.
- [ ] **Step 3: Implement `install.ps1`.** Force TLS 1.2; `$ErrorActionPreference = 'Stop'`; quote every path.
- [ ] **Step 4: Run** — PASS. Then re-run the same command: exit 0, Python not downloaded again.
- [ ] **Step 5: Interrupted install test** `test_install_recovers`: run once with a `-Source` zip that is truncated → exit 1 and no `current.txt`; run again with the good zip → exit 0.
- [ ] **Step 6: Start it.** Run `python\pythonw.exe launch.pyw --no-tray --ui-port 8790 --port 51790` from the test home (with `SC_SHAKER_HOME` set) in the background; `GET http://127.0.0.1:8790/api/checks` answers with all six checks; `POST /api/quit` stops it.
- [ ] **Step 7: Implement `uninstall.ps1` and the .bat.** Test `test_uninstall_keeps_data` with `-KeepData` on the test home (skip the elevated restore with a hidden `-SkipConnector` switch used only by the test): everything but `data\` is gone.
- [ ] **Step 8: Commit** `Add the installer, uninstaller and double-click starter`.

### Task 10: Issue templates, release workflow, docs

**Files:**
- Create: `.github/ISSUE_TEMPLATE/bug_report.md`, `.github/ISSUE_TEMPLATE/feature_request.md`
- Modify: `.github/workflows/build.yml` (`on:` becomes only `workflow_dispatch:`; leave a comment why), `.github/README.md`, `docs/SHAKER.md`, `run-shaker.bat` (comment: data now in the shared data folder), `make-shortcut.bat` (unchanged behaviour; comment pointing installed users to the page switch)

- [ ] **Step 1: `bug_report.md`.** Front matter `name: Bug report`, `about: Something isn't working`, `labels: bug`. Body: a pre-filled Markdown boilerplate with headings and instructions — What happened / what you expected; Game branch (LIVE, PTU, EPTU) and whether you tried LIVE too; Did you start SC Shaker before the game, and what the top line of the control page says; The D-BOX line from the game log (`<game folder>\<branch>\Game.log`, search for `DBOX`, paste the line, e.g. `DBOX successfully initialized`); The report (control page → setup block → **Copy report**, or the tray icon → **Copy report for a bug report**; paste it here); If you can't get the report: attach `shaker.log` (installed: `%LOCALAPPDATA%\SC Shaker\data\shaker.log`; git clone before 0.2.0: the repository folder) and the output of `python tools/patch_connector.py --status`; Your shaker, amplifier and sound card.
- [ ] **Step 2: `feature_request.md`** (what you'd like, why, anything you've seen elsewhere).
- [ ] **Step 3: `build.yml`** trigger change only.
- [ ] **Step 4: README.** Install becomes: 1. install D-BOX HaptiSync Center; 2. download `Install-SC-Shaker.bat` from the latest release and double-click it (or paste the one-liner `irm https://github.com/poxin13/sc-shaker/releases/latest/download/install.ps1 | iex` into PowerShell); 3. follow the setup checklist at the top of the page. Replace "The app has to be running first: the game connects once while it loads" with the established behaviour (start the app before the game to be safe; a game already running connects the next time it sets up D-BOX). Move the old manual steps to "Developers: running from a git clone". Updating and Uninstall sections; "Reporting a problem" pointing at New issue and Copy report. Keep the CIG warning box and the Required Notice.
- [ ] **Step 5: `docs/SHAKER.md`:** checklist, Set up connector, Copy report, updates, Start with Windows, export/import, uninstall, data folder location; fix the "connects once" wording.
- [ ] **Step 6:** Scan every changed file and commit message for the assistant's name: none.
- [ ] **Step 7: Commit** `Issue templates, manual-only workflow, docs for the installer`.

### Task 11: Release and the owner's switch-over (needs the owner's go-ahead)

- [ ] **Step 1:** Full test run and the simulated game check pass on the branch; merge `easy-install` into `main` (owner's say-so).
- [ ] **Step 2:** With the owner's explicit OK: push `main`, tag `v0.2.0`, and create a **draft** release with `gh release create v0.2.0 --draft --title "SC Shaker 0.2.0" --notes-file <notes> installer/install.ps1 installer/Install-SC-Shaker.bat`. The owner reviews and publishes it.
- [ ] **Step 3:** After publishing, check `https://github.com/poxin13/sc-shaker/releases/latest/download/install.ps1` returns the file.
- [ ] **Step 4:** Owner switch-over, per the spec: quit the old copy; run the released installer; confirm settings arrived (the old clone already moved them into `%LOCALAPPDATA%\SC Shaker\data` when it last ran Task 1's code; otherwise **Import settings** from `Documents\SC Shaker backup 2026-12-04\shaker.json`); **Set up connector** if the checklist asks; then, confirming each, remove the old Desktop shortcut and `%USERPROFILE%\.sc-shaker`.
