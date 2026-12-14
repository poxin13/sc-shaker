"""The control page, checked as text: it is one file with no build step."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
PAGE = (ROOT / "shaker/static/index.html").read_text(encoding="utf8")


GONE = ["Copy report", "Check now", "Release notes", "is available", "Signal to the shaker, last second",
        "Rescan sound cards", "Shaker tuning", "Auto sweep", "Use as lowest", "Use as strongest",
        "Use as highest", "Tone level", "Record session", '"Replay"', "Check for updates daily",
        "Start SC Shaker with Windows", "Export settings", "Import settings", "Received from the game",
        'label: "Master"', 'label: "Ducking"', "Heartbeat starts at"]
NEW = ["Live signal to the shaker", "What's new", "Check for updates", "Sound card", "Send to",
       "Look for sound cards again", "Tune to your seat", "Sweep the range", "Set as lowest",
       "Steady hums start at", "Set as hums start", "Set as strongest", "Set as highest", "Tone volume", "Start recording", "Check for updates every day",
       "Start with Windows", "Save to a file", "Load from a file", "Game connection",
       "Nothing yet. Start the game and get in a ship.", "Something wrong?"]


def test_wording():
    assert [s for s in GONE if s in PAGE] == [] and [s for s in NEW if s not in PAGE] == []


def tab_panel(name):
    """The markup of one tab panel, up to the next panel or the end of the page."""
    part = PAGE[PAGE.index(f'id="panel-{name}"'):]
    ends = [i for i in (part.find('role="tabpanel"', 1), part.find("</main>")) if i > 0]
    return part[:min(ends)]


def test_shaker_setup_tab():
    setup = tab_panel("setup")
    for text in ("<h2>Sound card</h2>", "The output your shaker's amplifier is plugged into.",
                 'id="device"', ">Both channels<", ">Left<", ">Right<", 'id="rescan"', 'id="audio"',
                 "<h2>Tune to your seat</h2>",
                 "Find where your seat shakes best: play the tone, slide it, and mark four points. "
                 "Effects are kept between the lowest and highest.",
                 'id="band"', 'id="tone"', 'id="tone-down"', 'id="tone-up"', 'data-pulse="1"', 'id="sweep"',
                 'id="tone-rows"'):
        assert text in setup, text
    assert setup.index("<h2>Sound card</h2>") < setup.index("<h2>Tune to your seat</h2>")
    # four numbered steps, lowest first, each keeping its button's id
    steps = setup[setup.index("<ol"):setup.index("</ol>")]
    at = [steps.index(f'id="{i}"') for i in ("mark-low", "mark-hum", "mark-centre", "mark-high")]
    assert at == sorted(at)
    for help_line in ("Where knocking stops at the bottom.",
                      "Where the seat still answers firmly. G-force, thrust and the other steady hums "
                      "stay at or above it.",
                      "Where the seat shakes hardest. Effects are pitched around it.",
                      "Where the shake turns into a buzz you can hear.", "Start low."):
        assert help_line in PAGE, help_line
    # the exact frequency sliders sit in the steps
    for key in ("band_low", "hum_low", "centre", "band_high"):
        assert re.search(rf'parent: \$\("#step-\w+"\), id: "{key}"', PAGE), key
    assert "Choose one under Output" not in PAGE and "Choose one under Sound card" in PAGE


def test_steady_hums_step_and_mark():
    setup = tab_panel("setup")
    steps = setup[setup.index("<ol"):setup.index("</ol>")]
    # the second step, between Lowest and Strongest, with its own Set as button
    at = [steps.index(f'id="{i}"') for i in ("step-low", "step-hum", "step-centre", "step-high")]
    assert at == sorted(at)
    hum = steps[steps.index('id="step-hum"'):steps.index('id="step-centre"')]
    assert 'id="mark-hum"' in hum and ">Set as hums start<" in hum
    assert re.search(r'parent: \$\("#step-hum"\), id: "hum_low", label: "Steady hums start at"', PAGE)
    assert 'extra: $("#mark-hum")' in PAGE
    # a fourth mark on the strip, draggable and keyboard-movable like the others
    band = setup[setup.index('id="band"'):setup.index('id="tone-hz"')]
    mark = re.search(r'<div [^>]*id="mk-hum"[^>]*>', band).group(0)
    for text in ('role="slider"', 'tabindex="0"', 'aria-label="Steady hums start at"', 'data-key="hum_low"'):
        assert text in mark, text
    assert re.search(r"const LIMITS = \{[^}]*hum_low: \[10, 80\]", PAGE)
    assert re.search(r"const NAMES = \{[^}]*hum_low: ", PAGE)
    assert re.search(r'const markEls = \{[^}]*hum_low: \$\("#mk-hum"\)', PAGE)
    assert '["mark-hum", "hum_low"]' in PAGE
    # the mark, the step and the keyboard all go by where the hums really start
    assert "hum_low: s.hum_low" in lift("paintTuning")
    assert "markHz(v, key)" in lift("paintBand") and "markHz(bandNow, key)" in PAGE
    assert "humValue(" in lift("setMark")


def test_hum_floor_follows_the_engine():
    # the same rule as engine.hum_floor: hum_low held between Lowest and Strongest,
    # 0 (or anything at or under Lowest) is Lowest
    got = run_node(lift("humFloor") + """
console.log(JSON.stringify([
  humFloor({band_low: 24, centre: 29, band_high: 60, hum_low: 0}),
  humFloor({band_low: 24, centre: 29, band_high: 60, hum_low: 27}),
  humFloor({band_low: 24, centre: 29, band_high: 60, hum_low: 35}),
  humFloor({band_low: 24, centre: 29, band_high: 60, hum_low: 20}),
  humFloor({band_low: 24, centre: 29, band_high: 60, hum_low: 24}),
  humFloor({band_low: 24, centre: 29, band_high: 60}),
  humFloor({band_low: 40, centre: 25, band_high: 60, hum_low: 50}),
]));
""")
    assert got == [24, 27, 29, 24, 24, 24, 40]
    from shaker.engine import hum_floor
    for s in ({"band_low": 24, "centre": 29, "hum_low": 27}, {"band_low": 24, "centre": 29, "hum_low": 35},
              {"band_low": 24, "centre": 29, "hum_low": 20}, {"band_low": 40, "centre": 25, "hum_low": 50}):
        assert hum_floor(s) == run_node(lift("humFloor") + f"console.log(humFloor({json.dumps(s)}));"), s


def test_hum_value_stores_the_nearest_point_it_can_be():
    # what the page stores for hums starting at a frequency: never above Strongest;
    # at Lowest it is kept; dragged or stepped under Lowest it follows Lowest again
    # (0); set with the tone it is kept even under Lowest
    got = run_node(lift("humValue") + """
const v = {band_low: 24, centre: 29, band_high: 60, hum_low: 0};
const odd = {band_low: 40, centre: 25, band_high: 60};
console.log(JSON.stringify([humValue(v, 27), humValue(v, 26.6), humValue(v, 35), humValue(v, 24),
                            humValue(v, 23), humValue(v, 15), humValue(odd, 50),
                            humValue(v, 24, true), humValue(v, 20, true), humValue(v, 35, true),
                            humValue(odd, 50, true)]));
""")
    assert got == [27, 27, 29, 24, 0, 0, 0, 24, 20, 29, 25]


def tuning_strip():
    """The strip's setMark with what it needs, and stand-ins for painting and sending."""
    consts = "".join(re.search(rf"^const {name} = .*\n", PAGE, re.M).group(0)
                     for name in ("LIMITS", "clampTo", "markHz"))
    return consts + lift("humFloor") + lift("humValue") + lift("setMark") + """
let bandNow = {band_low: 27, hum_low: 0, centre: 29, band_high: 60};
let markHeld = 0;
const sent = {};
function paintBand(v) { bandNow = v; }
function change(patch) { Object.assign(sent, patch); }
"""


def test_set_as_hums_start_holds_when_lowest_is_lowered():
    # Lowest at 27, where the hums feel firm: set the hums there with the tone,
    # then lower Lowest to 24 for deeper booms; the hums stay at 27
    got = run_node(tuning_strip() + """
const out = [];
out.push(setMark("hum_low", 27, true), sent.hum_low);
bandNow = {...bandNow, band_low: 24};
out.push(humFloor(bandNow));
// the tone under Lowest: the hums sit on Lowest for now, and at 25 once Lowest is under it
bandNow = {...bandNow, band_low: 27};
out.push(setMark("hum_low", 25, true), sent.hum_low);
bandNow = {...bandNow, band_low: 24};
out.push(humFloor(bandNow));
// dragged under Lowest, the hums follow Lowest again; dragged onto it, they are kept there
bandNow = {...bandNow, band_low: 27};
out.push(setMark("hum_low", 26), sent.hum_low, setMark("hum_low", 27), sent.hum_low);
console.log(JSON.stringify(out));
""")
    assert got == [27, 27, 27, 27, 25, 25, 27, 0, 27, 27]
    # the Set as buttons are the tone's way in
    buttons = PAGE[PAGE.index('for (const [id, key] of [["mark-low"'):PAGE.index("function paintTuning")]
    assert "setMark(key, want, true)" in buttons


def test_recordings_tab():
    rec = tab_panel("recordings")
    assert ("Record what the game sends while you fly, then play it back here to adjust the sliders "
            "without the game running.") in rec
    assert 'id="record"' in rec and 'id="recordings"' in rec and 'id="rec-note"' in rec
    paint = lift("paintRecordings")
    for text in ('"Play"', '"Stop"', '"Delete"', "recordingWhen(", "lengthText(", "megabytes("):
        assert text in paint, text
    assert '"Stop recording"' in PAGE and '"Start recording"' in PAGE


def test_recording_when():
    got = run_node(lift("recordingStart") + lift("recordingWhen") + """
const now = new Date(2026, 11, 5, 14, 0, 0);
console.log(JSON.stringify([
  recordingWhen("session-20261205-132512.jsonl", now),
  recordingWhen("session-20261204-022050.jsonl", now),
  recordingWhen("session-20261128-090000.jsonl", now),
  recordingWhen("session-20251231-235900.jsonl", now),
  recordingWhen("my-flight.jsonl", now),
]));
""")
    assert got == ["Today 13:25", "Yesterday 02:20", "28 Nov 09:00", "31 Dec 2025 23:59", ""]


def test_recording_length():
    got = run_node(lift("recordingStart") + lift("lengthText") + """
const start = recordingStart("session-20261205-132512.jsonl").getTime() / 1000;
console.log(JSON.stringify([
  lengthText(28), lengthText(79.4), lengthText(480), lengthText(5400), lengthText(-3), lengthText(NaN),
  lengthText(start + 79 - start), recordingStart("my-flight.jsonl"),
]));
""")
    assert got == ["28 s", "79 s", "8 min", "1 h 30 min", "", "", "79 s", None]


def test_the_app_says_when_each_recording_was_last_written(tmp_path):
    # the page's length for a recording is this less the start time in its name
    import os
    from shaker import app as app_mod
    app = app_mod.App(tmp_path)
    app.captures.mkdir()
    old, new = app.captures / "session-20261204-022050.jsonl", app.captures / "session-20261205-132512.jsonl"
    for path, when in ((old, 1_000_000.0), (new, 2_000_000.0)):
        path.write_text("{}\n", encoding="utf8")
        os.utime(path, (when, when))
    assert app.recordings() == [{"name": new.name, "bytes": new.stat().st_size, "modified": 2_000_000.0},
                                {"name": old.name, "bytes": old.stat().st_size, "modified": 1_000_000.0}]


def test_replay_position_moves_to_the_recordings_tab():
    # the bar says only what is being replayed; the position sits by its recording
    replaying = re.search(r'setStatus\("live", "Replaying".*', PAGE).group(0)
    assert "position" not in replaying and " s in" not in replaying
    assert '" s in"' in PAGE[PAGE.index("// ---------- recordings"):PAGE.index("function setStatus")]


def test_app_tab():
    app = tab_panel("app")
    for text in ("<h2>App</h2>", 'id="app-version"', 'id="app-check"', "Check for updates every day",
                 'id="startup-row"', "Start with Windows", "Your sliders and choices, to keep or move to another PC.",
                 'id="export-settings"', 'id="import-settings"', "Something wrong?", 'id="report-app"',
                 "<h2>Game connection</h2>", 'id="seen"', 'id="checks"', "<h2>Setup checks</h2>"):
        assert text in app, text
    at = [app.index(s) for s in ("<h2>App</h2>", "<h2>Game connection</h2>", "<h2>Setup checks</h2>")]
    assert at == sorted(at)
    for text in ("updates a second", "Start SC Shaker before the game", "shipName(game.vehicle)",
                 "Nothing yet. Start the game and get in a ship.", "game.port"):
        assert text in PAGE, text
    # every check is listed, not only the failing ones
    assert 'c.state !== "ok") kids.push' not in lift("paintChecks")
    # the App tab's Report a bug counts as a click on Report a bug
    assert "#report-app" in PAGE[PAGE.index('document.addEventListener("click"'):]


def test_up_to_date_only_after_a_check_that_found_nothing():
    got = run_node(lift("versionLine") + """
console.log(JSON.stringify([versionLine("0.4.0", false), versionLine("0.4.0", true)]));
""")
    assert got == ["SC Shaker 0.4.0", "SC Shaker 0.4.0 is up to date"]
    assert "versionLine(u.current, upToDate)" in PAGE[PAGE.index("function paintUpdate"):]
    check = lift("checkNow")
    assert "upToDate = !u.available" in check
    # the result note clears after a while, like the Report a bug note
    assert "setTimeout(" in check and "NOTE_MS" in check
    assert "const NOTE_MS = 20000;" in PAGE and "setTimeout(clearReport, NOTE_MS)" in PAGE


def test_small_text_style_leaves_the_switches_alone():
    # every option switch is a "seg small" group: a bare .small rule would restyle them all
    assert 'className: "seg small"' in PAGE
    assert not re.search(r"^\s*\.small\b[^{]*\{", PAGE, re.M)
    assert 'class="fine" id="audio"' in PAGE and 'line.className = "fine"' in PAGE


def test_limiter_names_overall_strength():
    assert "Lower the master" not in PAGE and "Lower Overall strength" in PAGE


def test_check_and_update_live_together():
    bar = PAGE[PAGE.index('id="bar"'):]
    bar = bar[:bar.index("</header>")]
    assert 'id="update-line"' in bar
    paint = PAGE[PAGE.index("function paintUpdate"):]
    paint = paint[:paint.index("\n}\n")] + lift("versionLine")
    for text in ("Check for updates", "Update now", "What's new", " is ready", " is up to date"):
        assert text in paint
    assert "updates-now" in paint and "updates-note" in paint
    for gone in ("Check now", "Release notes", "is available"):
        assert gone not in PAGE


def test_four_tabs():
    assert 'role="tablist"' in PAGE and PAGE.count('role="tabpanel"') == 4
    for t in ("effects", "setup", "recordings", "app"):
        assert f'id="tab-{t}"' in PAGE and f'id="panel-{t}"' in PAGE
    assert '"scshaker.tab"' in PAGE


def test_banner_and_bar_sit_outside_the_tabs():
    first_panel = PAGE.index('role="tabpanel"')
    assert (PAGE.index('id="bar"') < PAGE.index('id="update-line"')
            < PAGE.index('id="banner"') < first_panel)


def test_bar_holds_its_parts_in_order():
    bar = PAGE[PAGE.index('id="bar"'):]
    bar = bar[:bar.index("</header>")]
    at = [bar.index(s) for s in ("<h1>", 'id="game"', 'id="setup-chip"', 'id="update-line"',
                                 'id="report"', 'id="mute"')]
    assert at == sorted(at)
    after = PAGE[PAGE.index("</header>"):PAGE.index('role="tablist"')]
    at = [after.index(s) for s in ('id="banner"', 'id="report-note"', 'id="report-text"')]
    assert at == sorted(at)
    assert 'role="alert"' in after[:after.index('id="report-note"')]


def test_report_a_bug():
    assert "Report a bug" in PAGE and "Copy report" not in PAGE
    assert "Copied your setup details" in PAGE and "issues/new" in PAGE


def test_the_ab_box_is_gone():
    assert "Try new feel" not in PAGE and "/api/feel" not in PAGE and "feel_b" not in PAGE


def test_tray_says_report_a_bug():
    assert "Report a bug (copies your setup details)" in (ROOT / "shaker/tray.py").read_text(encoding="utf8")


def lift(name):
    """A top-level function of the page script, as source."""
    found = re.search(rf"function {name}\([^)]*\) \{{.*?\n\}}\n", PAGE, re.S)
    assert found, f"no top-level function {name} in the page"
    return found.group(0)


def run_node(js):
    """Run a script under node and return what it printed, read as JSON."""
    node = shutil.which("node")
    if not node:
        pytest.skip("node is not installed")
    done = subprocess.run([node, "-e", js], capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def test_pick_tab():
    got = run_node(lift("pickTab") + """
const IDS = ["effects", "setup", "recordings", "app"];
console.log(JSON.stringify([pickTab("app", IDS), pickTab("feel", IDS), pickTab(null, IDS)]));
""")
    assert got == ["app", "effects", "effects"]


def test_check_summary():
    got = run_node(lift("checkSummary") + """
const warn = {id: "game", state: "warn", title: "Star Citizen is not connected"};
const fail = (id) => ({id, state: "fail", title: id});
const ok = {id: "port", state: "ok", title: "Listening"};
console.log(JSON.stringify([
  checkSummary([]),
  checkSummary([ok, warn]),
  checkSummary([fail("dbox"), warn, fail("sound")]),
  checkSummary([ok, fail("sound")]),
]));
""")
    assert got == [
        {"state": "ok", "text": "Setup looks good"},
        {"state": "warn", "text": "Star Citizen is not connected"},
        {"state": "fail", "text": "2 setup problems"},
        {"state": "fail", "text": "1 setup problem"},
    ]


def test_ship_name():
    got = run_node(lift("shipName") + """
console.log(JSON.stringify([shipName("ANVL_Hornet_F7CM_Mk2"), shipName(""), shipName(undefined)]));
""")
    assert got == ["Hornet F7CM Mk2", "", ""]


def test_reorder_controls():
    assert "draggable" in PAGE and "Move " in PAGE


def test_effects_columns_and_options():
    for i in ("col-weapons", "col-flight", "col-systems", "col-mix", "foot", "mix", "hum-cap", "priority"):
        assert f'id="{i}"' in PAGE or f'id: "{i}"' in PAGE
    for text in ("Bigger hits feel deeper", "Incoming hits cut through", "Drops the tone", "Flutter",
                 "Steady", "Smooth", "Rough", "Keep at most", "hums at once", "Which ones win",
                 "Overall strength", "Hits push the hum down", "Your guns push the hum down", "Starts at"):
        assert text in PAGE
    for key in ("size_pitch", "cut_through", "g_drop", "steady_maneuver", "rough_thrust", "heartbeat_min_bpm"):
        assert key in PAGE
    assert "makeMovable" not in PAGE


def test_effect_names_have_a_question_mark_with_an_instant_tip():
    fader = PAGE[PAGE.index("function fader("):PAGE.index("const paint = (v)")]
    # each effect's name is followed by a ? mark; the slider already reads the hint out
    assert 'className: "help"' in fader and 'setAttribute("aria-hidden", "true")' in fader
    # hovering the ? shows the hint at once: a CSS rule, no delay, no slow browser tooltip
    rules = re.findall(r"([^{}]*\.help:hover[^{}]*)\{([^}]*)\}", PAGE)
    assert any("> .tip" in sel and "display: block" in body for sel, body in rules)
    tip = re.search(r"\n\s*\.tip \{([^}]*)\}", PAGE).group(1)
    assert "transition" not in tip and "delay" not in tip
    assert 'title: hint || ""' not in PAGE


def test_columns_in_order_with_on_foot_under_ship_systems_and_mix_last():
    at = [PAGE.index(f'id="{i}"') for i in ("col-weapons", "col-flight", "col-systems", "foot", "col-mix", "mix")]
    assert at == sorted(at)
    assert PAGE.index('id="col-flight"') < PAGE.index('id="priority"') < PAGE.index('id="col-systems"')


def test_moved_settings_have_one_control_each():
    # Master, Ducking and the heartbeat threshold live on the Effects tab now, under their new names.
    for gone in ('"Master"', '"Ducking"', "Heartbeat starts at", "master-rows", "In a ship<"):
        assert gone not in PAGE
    for key in ("master", "ducking", "gun_ducking", "heartbeat_min_bpm"):
        assert len(re.findall(rf"change\(\{{ {key}: ", PAGE)) == 1, key


def test_hums_in():
    got = run_node(lift("humsIn") + """
console.log(JSON.stringify([
  humsIn(["shipgun", "thrust", "gforce", "bogus"], ["gforce", "thrust", "speed"]),
  humsIn(undefined, ["gforce", "thrust"]),
  humsIn(["thrust", "thrust"], ["gforce", "thrust"]),
]));
""")
    assert got == [["thrust", "gforce", "speed"], ["gforce", "thrust"], ["thrust", "gforce"]]


def test_with_hum_order():
    got = run_node(lift("withHumOrder") + """
console.log(JSON.stringify([
  withHumOrder(["shipgun", "thrust", "gforce", "power"], ["gforce", "thrust"]),
  withHumOrder(undefined, ["gforce", "thrust"]),
]));
""")
    assert got == [["gforce", "thrust", "shipgun", "power"], ["gforce", "thrust"]]


def test_page_script_parses():
    node = shutil.which("node")
    if not node:
        pytest.skip("node is not installed")
    script = re.search(r"<script>(.*)</script>", PAGE, re.S).group(1)
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / "page.js"
        path.write_text(script, encoding="utf8")
        done = subprocess.run([node, "--check", str(path)], capture_output=True, text=True)
    assert done.returncode == 0, done.stderr


def test_merge_keeps_lists_as_lists():
    node = shutil.which("node")
    if not node:
        pytest.skip("node is not installed")
    src = re.search(r"function merge\(into, from\) \{.*?\n\}\n", PAGE, re.S).group(0)
    js = src + """
const first = merge({}, {order: {ship: ["a", "b"]}});
const one = JSON.stringify(first);
const second = merge(first, {order: {foot: ["c"]}});
const two = JSON.stringify(second);
merge(second, {order: {ship: ["b", "a"]}});
console.log(JSON.stringify([one, two, JSON.stringify(second), Array.isArray(second.order.ship)]));
"""
    done = subprocess.run([node, "-e", js], capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    import json
    one, two, three, is_list = json.loads(done.stdout)
    assert json.loads(one) == {"order": {"ship": ["a", "b"]}}
    assert json.loads(two) == {"order": {"ship": ["a", "b"], "foot": ["c"]}}
    assert json.loads(three) == {"order": {"ship": ["b", "a"], "foot": ["c"]}}
    assert is_list is True


def test_the_quantum_hum_sits_under_quantum_travel():
    order = re.search(r"const ROW_ORDER = \[([^\]]*)\]", PAGE).group(1)
    ids = re.findall(r'"(\w+)"', order)
    assert ids.index("quantum_hum") == ids.index("quantum") + 1
    assert ids.index("wormhole_tunnel") == ids.index("wormhole") + 1
    assert ids.index("boost") == ids.index("thrust") + 1 and ids.index("atmosphere") == ids.index("speed") + 1
