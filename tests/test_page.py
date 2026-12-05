"""The control page, checked as text: it is one file with no build step."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
PAGE = (ROOT / "shaker/static/index.html").read_text(encoding="utf8")


def test_check_and_update_live_together():
    bar = PAGE[PAGE.index('id="bar"'):]
    bar = bar[:bar.index("</header>")]
    assert 'id="update-line"' in bar
    paint = PAGE[PAGE.index("function paintUpdate"):]
    paint = paint[:paint.index("\n}\n")]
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
    for i in ("col-weapons", "col-flight", "col-systems", "col-foot", "mix", "hum-cap", "priority"):
        assert f'id="{i}"' in PAGE or f'id: "{i}"' in PAGE
    for text in ("Bigger hits feel deeper", "Incoming hits cut through", "Drops the tone", "Flutter",
                 "Steady", "Smooth", "Rough", "Keep at most", "hums at once", "Which ones win",
                 "Overall strength", "Hits push the hum down", "Your guns push the hum down", "Starts at"):
        assert text in PAGE
    for key in ("size_pitch", "cut_through", "g_drop", "steady_maneuver", "rough_thrust", "heartbeat_min_bpm"):
        assert key in PAGE
    assert "makeMovable" not in PAGE


def test_columns_in_order_with_mix_under_ship_systems():
    at = [PAGE.index(f'id="{i}"') for i in ("col-weapons", "col-flight", "col-systems", "mix", "col-foot")]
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
