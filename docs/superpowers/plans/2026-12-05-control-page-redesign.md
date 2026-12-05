# Control Page Redesign Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Lay the control page out in four full-width tabs with plain wording, and turn the finished A/B test into ordinary settings, for release 0.4.0.

**Architecture:** The A/B switches become top-level settings with the owner's defaults (settings, then telemetry, then engine); two rejected behaviours and the old pumping duck are removed. The single-file page `shaker/static/index.html` is reworked in place: a top bar and setup banner on every tab, then Effects / Shaker setup / Recordings / App tabs, with the kept options beside the sliders they change.

**Tech Stack:** Python 3.13 (numpy), one HTML file with plain JavaScript and CSS, pytest; node for the page-script tests.

**Spec:** `docs/superpowers/specs/2026-12-05-control-page-redesign-design.md` (read it: its wording and hint tables are exact copy for this plan).

## Global Constraints

- Work on the local branch `feel-ab`; commit there; never push, tag, merge or release.
- Python with every dependency: the scratchpad's `venv/Scripts/python.exe` (each task brief gives the full path). Fast suite: `<python> -m pytest tests -q -m "not slow"`.
- Never start the SC Shaker app (`run-shaker.bat`, `python -m shaker`, the installed copy) from a tool. Never run the installer.
- The page stays one file, plain JavaScript, no external resources, no build step. `tests/test_page.py` runs `node --check` on its script.
- The app's HTTP endpoints stay as they are, except `GET /api/feel`, which goes.
- Settings files from 0.3.0 and from the 0.3.0.1 test build load without error and keep every slider level. Setting keys and effect ids never change (labels may).
- The palette, the type face and the dark look stay.
- Wording on the page and in hints is exactly the spec's tables.
- No mention of any AI assistant in code, comments, docs or commit messages; no `Co-Authored-By` trailers. Use they/them for the owner.
- Two blank lines between top-level Python functions; tests follow the style of the file they are in.

## Review Focus

1. Windows display scaling at 125% makes a 1920 x 1080 screen a 1536 px wide page: the columns must wrap without sideways scrolling. (Task 8 checks 1536 x 740 and 1280 x 720.)
2. A remembered tab that no longer exists (or junk in `localStorage`) must open Effects, not a blank page. (Task 4: `pickTab` test.)
3. A saved ship order that lacks a hum (a new effect) or holds an unknown id must still list every hum in "Which ones win" and save a complete order. (Task 5: `humsIn` / `withHumOrder` tests.)
4. A settings file from the test build with `hum_cap: 3` must come up with the hum cap Off, not on. (Task 1: migration test.)
5. A failing setup check while the owner is on Recordings or App must still show its banner. (Task 4: banner sits outside every tab panel; Task 8 checks each tab.)

## Files

- `shaker/settings.py`: options, defaults, migration, effect labels, hints and panels.
- `shaker/app.py`, `shaker/web.py`: `meta()` gains `panel`; the feel endpoint goes.
- `shaker/ship.py`, `shaker/telemetry.py`: the hit rumble and calm fire go; the crash rule always applies.
- `shaker/engine.py`: options read from settings; the rumble level and the pumping duck go; hum cap 0 is off.
- `shaker/static/index.html`: the whole page.
- `shaker/tray.py`: one menu label.
- `shaker/__init__.py`, `docs/SHAKER.md`, `docs/releases/0.4.0.md`, `.github/README.md`, `docs/control-page*.png`: release.
- Tests: `tests/test_feel_settings.py` becomes `tests/test_options_settings.py`; `tests/test_feel_engine.py` becomes `tests/test_options_engine.py`; `tests/test_feel_telemetry.py` becomes `tests/test_options_telemetry.py` (use `git mv`); `tests/test_page.py`, `tests/test_settings_migration.py`, `tests/test_docs.py`, and any older test the new defaults break.

---

### Task 1: The A/B results as settings; effect labels, hints and panels

**Files:**
- Modify: `shaker/settings.py`, `shaker/app.py`, `shaker/web.py`
- Test: `tests/test_options_settings.py` (from `tests/test_feel_settings.py` by `git mv`), `tests/test_settings_migration.py`

**Interfaces:**
- Produces:
  - `settings.OPTIONS: tuple[str, ...] = ("size_pitch", "g_drop", "steady_maneuver", "rough_thrust", "cut_through")`.
  - `DEFAULTS`: `size_pitch=True`, `g_drop=True`, `steady_maneuver=True`, `rough_thrust=True`, `cut_through=False`, `hum_cap=0` (0 is off, 1 to 6 the limit), `gun_ducking=0.0` (as today). `feel_b` and `FEEL` are gone.
  - `EFFECTS[id]["panel"]`, one of `"weapons"`, `"flight"`, `"systems"`, `"foot"`: weapons = shipgun, missile, explosion, impact, hit_taken, turret; flight = gforce, maneuver, thrust, speed, vtol, quantum, wormhole; systems = idle, power, gear, ship; foot = weapon, footstep, landing, eva, heartbeat.
  - `EFFECTS` labels and hints: the spec's "Row" lines of the wording table and its hints table (for example `hit_taken` label "Incoming hits", `maneuver` label "Turning"). Ids unchanged.
  - `App.meta()` items gain `"panel"`. `App.feel_meta` and `GET /api/feel` are gone (the handler answers 404 like any unknown path).
  - `Settings.update`: each `OPTIONS` key is stored as `bool(value)`; `hum_cap` is clamped to 0..6 and rounded to an int, keeping the old value for junk.
  - `Settings.load`: if the stored dict has `"feel_b"`, its `OPTIONS` keys and `hum_cap` are not applied (they take the defaults) and `feel_b` is dropped; everything else in the file applies.

- [ ] **Step 1: Write the failing tests** in `tests/test_options_settings.py` (replace the old feel tests; keep the order tests that still apply):

```python
def test_option_defaults(tmp_path):
    d = Settings(tmp_path / "shaker.json").data
    assert {k: d[k] for k in OPTIONS} == {"size_pitch": True, "g_drop": True,
        "steady_maneuver": True, "rough_thrust": True, "cut_through": False}
    assert d["hum_cap"] == 0 and d["gun_ducking"] == 0.0 and "feel_b" not in d


def test_options_merge(tmp_path):
    s = Settings(tmp_path / "shaker.json")
    s.update({"size_pitch": 0, "cut_through": 1, "bogus": True})
    assert s.data["size_pitch"] is False and s.data["cut_through"] is True and "bogus" not in s.data


@pytest.mark.parametrize("given, kept", [(0, 0), (9, 6), (2.6, 3), (-1, 0), ("x", 0), (None, 0)])
def test_hum_cap_clamped(tmp_path, given, kept): ...   # update({"hum_cap": given}) -> kept


def test_test_build_file_takes_the_new_defaults(tmp_path):
    path = tmp_path / "shaker.json"
    path.write_text(json.dumps({
        "feel_b": {"size_pitch": False, "cut_through": True, "fewer_at_once": False, "steady_ducking": True},
        "hum_cap": 3, "ducking": 0.0, "gun_ducking": 0.25,
        "effects": {"gforce": {"gain": 0.8, "on": False}},
        "order": {"ship": ["thrust", "gforce"]}}), encoding="utf8")
    d = Settings(path).data
    assert d["size_pitch"] is True and d["cut_through"] is False and d["hum_cap"] == 0
    assert d["ducking"] == 0.0 and d["gun_ducking"] == 0.25
    assert d["effects"]["gforce"] == {"gain": 0.8, "on": False}
    assert d["order"]["ship"][:2] == ["thrust", "gforce"] and "feel_b" not in d


def test_030_file_gets_the_defaults(tmp_path): ...   # {"ducking": 0.4, "effects": {...}} -> options default, hum_cap 0, ducking 0.4


def test_every_effect_has_a_panel():
    panels = {k: v["panel"] for k, v in EFFECTS.items()}
    assert {k for k, p in panels.items() if p == "weapons"} == {"shipgun", "missile", "explosion", "impact", "hit_taken", "turret"}
    assert {k for k, p in panels.items() if p == "flight"} == {"gforce", "maneuver", "thrust", "speed", "vtol", "quantum", "wormhole"}
    assert {k for k, p in panels.items() if p == "systems"} == {"idle", "power", "gear", "ship"}
    assert {k for k, p in panels.items() if p == "foot"} == {k for k, v in EFFECTS.items() if v["group"] == "foot"}


def test_new_labels():
    assert {k: EFFECTS[k]["label"] for k in ("missile", "impact", "hit_taken", "maneuver", "speed", "vtol",
            "wormhole", "power", "ship", "weapon", "landing", "eva")} == {
        "missile": "Missile launches", "impact": "Collisions", "hit_taken": "Incoming hits",
        "maneuver": "Turning", "speed": "Speed", "vtol": "VTOL thrusters", "wormhole": "Jump points",
        "power": "Power up and down", "ship": "Seats and flight mode", "weapon": "Your weapons",
        "landing": "Jump landings", "eva": "Suit thrusters"}


def test_meta_has_panels_and_the_feel_endpoint_is_gone(tmp_path): ...
    # with make_app (as the existing tests do): every app.meta() item has "panel";
    # GET /api/feel through the web handler answers 404.
```

In `tests/test_settings_migration.py`, `test_hits_taken_is_not_named_after_a_kind` now expects the label "Incoming hits" (the id stays `hit_taken`).

- [ ] **Step 2: Run them to see them fail**

Run: `<python> -m pytest tests/test_options_settings.py tests/test_settings_migration.py -q`
Expected: FAIL (no `OPTIONS`, no `panel`, old labels).

- [ ] **Step 3: Implement** the Interfaces above in `shaker/settings.py`, `shaker/app.py` (`meta`, drop `feel_meta`) and `shaker/web.py` (drop the `/api/feel` branch and its docstring line). The engine still reads `feel_b` until Task 3; with no `feel_b` in the settings it plays the A path, which is expected between tasks.

- [ ] **Step 4: Run the fast suite**

Run: `<python> -m pytest tests -q -m "not slow"`
Expected: everything passes except tests in `tests/test_page.py` that look for the A/B box (Task 4 rewrites them); any other failure is this task's to fix.

- [ ] **Step 5: Commit**: `git add -A shaker tests && git commit -m "The A/B results become settings with the owner's defaults; effects get panels and new labels"`

---

### Task 2: Telemetry: the hit rumble and calm fire go; the crash rule always applies

**Files:**
- Modify: `shaker/ship.py`, `shaker/telemetry.py`
- Test: `tests/test_options_telemetry.py` (from `tests/test_feel_telemetry.py` by `git mv`), `tests/test_baseline.py` only if Step 4 says so

**Interfaces:**
- Consumes: nothing new.
- Produces: `ship.py` without `RUMBLE_PER_HIT`, `RUMBLE_MAX`, `_rumble_end` and every `set_level("rumble", ...)`; each incoming hit thuds (subject to `HIT_GAP`) as it does today with the switch off. The crash rule on the spike-wait path silences `hums("ship")` without reading any setting. `telemetry.py` without `CALM_*`, `_calm`, `_calm_scale` and the calm branches (shots use `SHOT_GAP` and full strength, as today with the switch off). Nothing reads `feel_b`.

- [ ] **Step 1: Write the failing tests** (remove the old rumble and calm tests; keep the crash test, now without the switch):

```python
def test_a_leftover_hit_rumble_switch_does_nothing(monkeypatch):
    plain = replay("b_hits", monkeypatch)
    s = copy.deepcopy(DEFAULTS); s["feel_b"] = {"hit_rumble": True}
    old = replay("b_hits", monkeypatch, s)
    assert old.engine.fired("hit_taken") == plain.engine.fired("hit_taken")
    assert "rumble" not in old.engine.levels


def test_a_leftover_calm_fire_switch_does_nothing(monkeypatch):
    s = copy.deepcopy(DEFAULTS); s["feel_b"] = {"calm_fire": True}
    rig = replay("g_burst", monkeypatch, s)
    assert [st for _, e, st, _ in rig.engine.triggers if e == "shipgun"] == [0.75] * 19


def test_a_crash_silences_the_ship_hums(...): ...   # today's crash test, with DEFAULTS and no switch
```

(`rig.engine.fired`, `.levels` and `.triggers` are the recording engine in `tests/rig.py`; check the exact tuple layout of `triggers` there.)

- [ ] **Step 2: Run them to see them fail**: `<python> -m pytest tests/test_options_telemetry.py -q`. Expected: FAIL (the switches still act).

- [ ] **Step 3: Implement** the Interfaces above.

- [ ] **Step 4: Run the fast suite.** If `tests/test_baseline.py` fails only because a clip ends in a crash that now silences hums, remove the affected level effects from `BASELINE_EFFECTS` with the comment `# 0.4.0: a crash that ends the flight always silences the ship hums`. Any other baseline difference is a bug.

- [ ] **Step 5: Commit**: `git commit -am "Hits always thud and shots keep full strength; a crash always silences the ship hums"` (include the renamed test file).

---

### Task 3: Engine: options from settings; no rumble level; one way to duck; hum cap 0 is off

**Files:**
- Modify: `shaker/engine.py`
- Test: `tests/test_options_engine.py` (from `tests/test_feel_engine.py` by `git mv`), plus any older engine test the new defaults break (likely `tests/test_engine_levels.py`)

**Interfaces:**
- Consumes: `settings.OPTIONS`, `settings.DEFAULTS` (Task 1).
- Produces:
  - `Engine._opt(self, key: str) -> bool`: `bool(self.s.get(key, DEFAULTS[key]))`, read each block; replaces `_b`.
  - `LEVELS` holds the `EFFECTS` levels only; `"rumble"`, `_FADER`, `LEVEL_PITCH["rumble"]`, the rumble's hold on cut-through and the `hit_taken`-to-rumble place mapping are gone. `hums(section)` lists `EFFECTS` levels only.
  - Ducking: today's `steady_ducking` path is the only one (the `else` branch and `DUCK_RELEASE` go); `gun_ducking` as today.
  - Hum cap: on when `int(s["hum_cap"]) >= 1` (junk or 0 is off); `fewer_at_once` and `DEFAULT_HUM_CAP` go.
  - With `DEFAULTS`, every clip renders bit-identically to the pre-task engine given `feel_b = {"size_pitch", "g_drop", "steady_maneuver", "rough_thrust", "steady_ducking": True}` (Step 0 and Step 5).

- [ ] **Step 0: Save the reference renders before changing anything.** With today's engine, render every clip in `tests/data/clips` through the real engine the way `render_clip` in the telemetry test file does (4800 Hz, 48-sample blocks, the clock patched), with `DEFAULTS` plus `feel_b` set to the five keys above, and save the output arrays to `ref-renders.npz` in the scratchpad (the brief gives the path), with a one-off script kept there too.

- [ ] **Step 1: Write the failing tests** in `tests/test_options_engine.py`: convert every `s["feel_b"] = {...}` to the top-level keys (`steady_ducking` simply disappears, it is always on; tests that compared ducking with the switch off go), and add:

```python
def test_turning_is_steady_by_default(clock):
    # the maneuver tone held at 0.6 with DEFAULTS: no 7 Hz swell (swing < 0.05);
    # with steady_maneuver False: swing > 0.2 (use swing() from test_engine_levels)


def test_hum_cap_zero_is_off(clock):
    # five ship hums held at 0.6: hum_cap 0 keeps every _cap_gain at 1.0;
    # hum_cap 2 leaves exactly two near 1.0 after 1 s


def test_there_is_no_rumble_level():
    assert "rumble" not in engine.LEVELS and "rumble" not in engine.hums("ship")
```

Where an older test checks the flutter, smooth thrust, a tone that G-force does not move, or hits not pitched by size, set that option to `False` in the test; do not change what it expects.

- [ ] **Step 2: Run them to see them fail**: `<python> -m pytest tests/test_options_engine.py -q`. Expected: FAIL (`_opt` missing, rumble still a level, cap still needs `fewer_at_once`).

- [ ] **Step 3: Implement** the Interfaces above.

- [ ] **Step 4: Run the fast suite**; fix every failure as Step 1 says.

- [ ] **Step 5: Compare with the reference renders**: render the same clips with plain `DEFAULTS` and compare with `ref-renders.npz` using `np.array_equal`. Expected: equal for every clip. Report the result in the task report.

- [ ] **Step 6: Commit**: `git commit -am "Engine: the kept options read from settings, one way to duck, no rumble level, hum cap 0 is off"` (include the renamed test file).

---

### Task 4: Page shell: the top bar, the setup banner and four tabs

**Files:**
- Modify: `shaker/static/index.html`, `shaker/tray.py`
- Test: `tests/test_page.py`

**Interfaces:**
- Consumes: `/api/meta`, `/api/checks`, `/api/state`, `/api/report` as today.
- Produces (page):
  - `<header id="bar">` holding, in order: the title, `#game` (the connection sentence), `#setup-chip`, `#update-line` (its button keeps the id `updates-now`), the **Report a bug** button `#report`, `#mute`. Directly after it, outside every tab panel: `#banner` (`role="alert"`, hidden when nothing fails), then `#report-note` and `#report-text`.
  - A `role="tablist"` with buttons `#tab-effects`, `#tab-setup`, `#tab-recordings`, `#tab-app` (labels Effects, Shaker setup, Recordings, App) and panels `#panel-effects`, `#panel-setup`, `#panel-recordings`, `#panel-app` (`role="tabpanel"`). Arrow keys move between tabs. The shown tab is stored in `localStorage` under `"scshaker.tab"`.
  - Pure functions, each declared as `function name(...) {` at top level so tests can lift them out:
    - `pickTab(saved, ids)`: `saved` if it is one of `ids`, else `"effects"`.
    - `checkSummary(items)`: `{state, text}`; any item with state `"fail"`: `{state: "fail", text: "1 setup problem"}` or `"N setup problems"`; else the first `"warn"` item: `{state: "warn", text: item.title}`; else `{state: "ok", text: "Setup looks good"}`.
    - `shipName(id)`: drop a leading run of capitals and its underscore, turn the remaining underscores into spaces (`"ANVL_Hornet_F7CM_Mk2"` to `"Hornet F7CM Mk2"`); `""` for empty or missing.
  - The connection sentence and the chip follow the spec's "The top bar" section; clicking the chip shows the App tab. The banner lists each failing item's title, detail and fix button (today's `FIXES`).
  - Today's sections move into the panels: Effects gets the trace and the effect sliders as they are now (Task 5 regroups them); Shaker setup gets Output and Shaker tuning; Recordings gets Recordings; App gets App, Received from the game, and the full checks list (today's `#check-items`). The A/B box, `buildFeel` and the `/api/feel` request go. The trace draws only while Effects is shown.
  - **Report a bug** runs today's `copyReport`; its note becomes "Copied your setup details. Paste them into a new issue on GitHub:" plus the link (the select-and-copy fallback stays). The note clears on the next click elsewhere or after 20 s.
  - `shaker/tray.py`: the menu item reads "Report a bug (copies your setup details)".

- [ ] **Step 1: Write the failing tests** in `tests/test_page.py` (replace `test_feel_box_and_controls`; update `test_check_and_update_live_together` for the bar):

```python
def test_four_tabs():
    assert 'role="tablist"' in PAGE and PAGE.count('role="tabpanel"') == 4
    for t in ("effects", "setup", "recordings", "app"):
        assert f'id="tab-{t}"' in PAGE and f'id="panel-{t}"' in PAGE
    assert '"scshaker.tab"' in PAGE


def test_banner_and_bar_sit_outside_the_tabs():
    first_panel = PAGE.index('role="tabpanel"')
    assert PAGE.index('id="bar"') < PAGE.index('id="banner"') < first_panel
    assert PAGE.index('id="bar"') < PAGE.index("updates-now") < PAGE.index('id="banner"')


def test_report_a_bug():
    assert "Report a bug" in PAGE and "Copy report" not in PAGE
    assert "Copied your setup details" in PAGE and "issues/new" in PAGE


def test_the_ab_box_is_gone():
    assert "Try new feel" not in PAGE and "/api/feel" not in PAGE and "feel_b" not in PAGE


def test_pick_tab(): ...      # node: pickTab("app", IDS) == "app"; pickTab("feel", IDS) == "effects"; pickTab(null, IDS) == "effects"
def test_check_summary(): ... # node: [] -> ok "Setup looks good"; one warn titled "Star Citizen is not connected" -> warn with that text;
                              #       two fails + a warn -> {"state": "fail", "text": "2 setup problems"}; one fail -> "1 setup problem"
def test_ship_name(): ...     # node: "ANVL_Hornet_F7CM_Mk2" -> "Hornet F7CM Mk2"; "" -> ""; undefined -> ""


def test_tray_says_report_a_bug():
    assert "Report a bug (copies your setup details)" in (ROOT / "shaker/tray.py").read_text(encoding="utf8")
```

The node tests lift each function with the same regex approach as `test_merge_keeps_lists_as_lists` (`function name(...) {` ... `\n}\n`) and print JSON results.

- [ ] **Step 2: Run them to see them fail**: `<python> -m pytest tests/test_page.py -q`. Expected: FAIL.

- [ ] **Step 3: Implement** the Interfaces above. Keep every hold timer, `merge()` and the keyed update-line rebuild as they are.

- [ ] **Step 4: Run the fast suite**; expected all pass.

- [ ] **Step 5: Commit**: `git commit -am "Control page: a top bar and setup banner on every tab, four tabs, Report a bug"`

---

### Task 5: Effects tab: four columns, options beside their sliders, Mix, Which ones win

**Files:**
- Modify: `shaker/static/index.html`
- Test: `tests/test_page.py`

**Interfaces:**
- Consumes: `meta[].panel`, `meta[].kind`, `meta[].group`, `meta[].hint` (Task 1); settings keys `size_pitch`, `cut_through`, `g_drop`, `steady_maneuver`, `rough_thrust`, `hum_cap`, `heartbeat_min_bpm`, `master`, `ducking`, `gun_ducking`, `order`.
- Produces (page):
  - Four column containers `#col-weapons`, `#col-flight`, `#col-systems` (with `#mix` under it), `#col-foot`, each a panel with the spec's heading and subtitle, filled from `/api/meta` by `panel`.
  - Compact rows: name (the hint as its `title` and as the slider's accessible description, shown on keyboard focus too), the option control under the name where the spec puts one (`gforce`: "Drops the tone" Off/On for `g_drop`; `maneuver`: Flutter/Steady for `steady_maneuver`; `thrust`: Smooth/Rough for `rough_thrust`; `heartbeat`: "Starts at" number and "bpm" for `heartbeat_min_bpm`), slider, value, On/Off, Test, activity line. No ▲ ▼ and no drag handle on rows (`makeMovable` goes).
  - Weapons options line: "Bigger hits feel deeper" (`size_pitch`), "Incoming hits cut through" (`cut_through`). Flight options line: "Keep at most" `<select id="hum-cap">` with Off (value 0) and 1 to 6, then "hums at once", and a "Which ones win" button that shows `#priority`.
  - `#priority`: the spec's explanation, then the ship hums (meta items with `kind == "level"` and `group == "ship"`) in saved order, with drag and ▲ ▼; every move saves `change({order: {ship: withHumOrder(saved, hums)}})` with today's 900 ms hold against snapping back.
  - Mix rows: Overall strength (`master`), Hits push the hum down (`ducking`), Your guns push the hum down (`gun_ducking`), with the spec's hints.
  - Every option control saves with `change({key: value})` and the 900 ms hold, and carries its hint from the spec's hints table ("Bigger hits feel deeper", "Incoming hits cut through", "Drops the tone", "Keep at most") the same way the rows do.
  - Pure functions, top level:
    - `humsIn(saved, hums)`: the hums in the order `saved` lists them, then any hum `saved` lacks, in `hums` order; ids that are not hums are left out.
    - `withHumOrder(saved, humOrder)`: `humOrder` followed by the ids of `saved` that are not in `humOrder`, in their order.
  - Columns: four on wide windows, wrapping to two and then one on narrow ones, never sideways scrolling.

- [ ] **Step 1: Write the failing tests:**

```python
def test_effects_columns_and_options():
    for i in ("col-weapons", "col-flight", "col-systems", "col-foot", "mix", "hum-cap", "priority"):
        assert f'id="{i}"' in PAGE or f'id: "{i}"' in PAGE
    for text in ("Bigger hits feel deeper", "Incoming hits cut through", "Drops the tone", "Flutter",
                 "Steady", "Smooth", "Rough", "Keep at most", "hums at once", "Which ones win",
                 "Overall strength", "Hits push the hum down", "Your guns push the hum down", "Starts at"):
        assert text in PAGE
    for key in ("size_pitch", "cut_through", "g_drop", "steady_maneuver", "rough_thrust", "heartbeat_min_bpm"):
        assert key in PAGE
    assert "makeMovable" not in PAGE


def test_hums_in(): ...        # node: humsIn(["shipgun", "thrust", "gforce", "bogus"], ["gforce", "thrust", "speed"]) == ["thrust", "gforce", "speed"]
def test_with_hum_order(): ... # node: withHumOrder(["shipgun", "thrust", "gforce", "power"], ["gforce", "thrust"]) == ["gforce", "thrust", "shipgun", "power"]
```

- [ ] **Step 2: Run them to see them fail**: `<python> -m pytest tests/test_page.py -q`. Expected: FAIL.

- [ ] **Step 3: Implement** the Interfaces above.

- [ ] **Step 4: Run the fast suite**; expected all pass.

- [ ] **Step 5: Commit**: `git commit -am "Effects tab: four columns, the kept options beside their sliders, a Mix panel and Which ones win"`

---

### Task 6: Shaker setup, Recordings and App tabs; the wording sweep

**Files:**
- Modify: `shaker/static/index.html`
- Test: `tests/test_page.py`

**Interfaces:**
- Produces (page), per the spec's tab sections and wording table:
  - Shaker setup: **Sound card** (lede; picker; "Send to" Both channels / Left / Right; "Look for sound cards again"; the playing line as small text) and **Tune to your seat** (lede; the band strip; tone controls with "Sweep the range"; an `<ol>` of the three steps with their help lines and "Set as lowest / strongest / highest", keeping the ids `mark-low`, `mark-centre`, `mark-high`; "Tone volume" with "Start low."; the exact frequency sliders beside or under the steps).
  - Recordings: the spec's lede, "Start recording" / "Stop recording", rows with date and time, length, size, "Play" / "Stop", "Delete".
  - App: **App** (version with "Check for updates", "Check for updates every day", "Start with Windows" where shown today, Settings "Save to a file" / "Load from a file" with the spec's line, "Something wrong?" with Report a bug), **Game connection** (state, updates a second, ship via `shipName`, port, the received list, empty text "Nothing yet. Start the game and get in a ship."), **Setup checks** (every item with state, detail and fix button).

- [ ] **Step 1: Write the failing test:**

```python
GONE = ["Copy report", "Check now", "Release notes", "is available", "Signal to the shaker, last second",
        "Rescan sound cards", "Shaker tuning", "Auto sweep", "Use as lowest", "Use as strongest",
        "Use as highest", "Tone level", "Record session", '"Replay"', "Check for updates daily",
        "Start SC Shaker with Windows", "Export settings", "Import settings", "Received from the game",
        'label: "Master"', 'label: "Ducking"', "Heartbeat starts at"]
NEW = ["Live signal to the shaker", "What's new", "Check for updates", "Sound card", "Send to",
       "Look for sound cards again", "Tune to your seat", "Sweep the range", "Set as lowest",
       "Set as strongest", "Set as highest", "Tone volume", "Start recording", "Check for updates every day",
       "Start with Windows", "Save to a file", "Load from a file", "Game connection",
       "Nothing yet. Start the game and get in a ship.", "Something wrong?"]


def test_wording():
    assert [s for s in GONE if s in PAGE] == [] and [s for s in NEW if s not in PAGE] == []
```

- [ ] **Step 2: Run it to see it fail**: `<python> -m pytest tests/test_page.py::test_wording -q`. Expected: FAIL listing the strings.

- [ ] **Step 3: Implement** the Interfaces above.

- [ ] **Step 4: Run the fast suite**; expected all pass.

- [ ] **Step 5: Commit**: `git commit -am "Shaker setup, Recordings and App tabs, in the new wording"`

---

### Task 7: Version 0.4.0, docs and release notes

**Files:**
- Modify: `shaker/__init__.py`, `tests/test_docs.py`, `docs/SHAKER.md`, `.github/README.md`
- Create: `docs/releases/0.4.0.md`

**Interfaces:**
- Produces: `__version__ = "0.4.0"`; `test_version_and_notes` expects `startswith("0.4.0")` and `docs/releases/0.4.0.md`. `docs/SHAKER.md`: the control page sections describe the tabs and the options as they now are (the "Trying new feel (A/B)" section goes; the options, the hum cap with Which ones win, and both ducking sliders are described in plain words, with today's numbers where the old section gave them). Release notes in the style of `docs/releases/0.3.0.md`: the new page, the kept options and their defaults, what was removed, the gun ducking slider, the missing-DLL fix, and that settings carry over (A/B positions reset to the new defaults). README alt text for the two screenshots describes the new page.

- [ ] **Step 1:** Change `tests/test_docs.py` to expect 0.4.0 and the notes; run it; expected FAIL.
- [ ] **Step 2:** Write the version, the notes and the docs.
- [ ] **Step 3:** Run the fast suite; expected all pass.
- [ ] **Step 4: Commit**: `git commit -am "0.4.0: docs and release notes for the new control page"`

---

### Task 8: Fit check and screenshots (done by the controller in the browser pane)

No implementer: this needs the browser pane and the stand-in page server (`pagestub/stub.py` in the scratchpad, outside the repo, started through the `page-stub` preview config, never the app).

- [ ] **Step 1:** Update the stand-in: drop `/api/feel`, add `panel` to `/api/meta`, a switch for one failing check, and a fake moving trace for the live screenshot.
- [ ] **Step 2:** At a 1920 x 930 viewport on Effects: `document.documentElement.scrollHeight <= 930`.
- [ ] **Step 3:** At 1536 x 740 and 1280 x 720, on each tab: `scrollWidth <= clientWidth` (no sideways scroll).
- [ ] **Step 4:** With the failing check on, the banner shows on each of the four tabs; the chip reads "1 setup problem" and opens App.
- [ ] **Step 5:** Drag a slider and an option during polling: no snap-back; reorder Which ones win: the order stays after reload.
- [ ] **Step 6:** Retake `docs/control-page.png` (Effects tab, 1920 x 1080) and `docs/control-page-live.png` (with the trace moving); commit: `git commit -am "Screenshots of the new control page"`.
