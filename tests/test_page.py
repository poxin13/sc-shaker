"""The control page, checked as text: it is one file with no build step."""
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
PAGE = (ROOT / "shaker/static/index.html").read_text(encoding="utf8")


def test_check_and_update_live_together():
    app_html = PAGE[PAGE.index("<h2>App</h2>"):]
    app_html = app_html[:app_html.index("</section>")]
    assert "Check now" not in app_html
    assert "updates-now" not in app_html and "app-version" not in app_html
    paint = PAGE[PAGE.index("function paintUpdate"):]
    paint = paint[:paint.index("\n}\n")]
    assert "Check now" in paint and "Update now" in paint
    assert "updates-now" in paint and "updates-note" in paint


def test_feel_box_and_controls():
    assert "Try new feel (A/B)" in PAGE and "/api/feel" in PAGE
    assert 'id="feel"' in PAGE and "hum-cap" in PAGE
    assert "hum_cap" in PAGE and "feel_b" in PAGE and "order:" in PAGE
    assert PAGE.index('id="trace"') < PAGE.index("Try new feel (A/B)")


def test_reorder_controls():
    assert "draggable" in PAGE and "Move " in PAGE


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
