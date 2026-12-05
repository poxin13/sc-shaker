import json
import re
from pathlib import Path

import shaker
from shaker.settings import DEFAULTS

ROOT = Path(__file__).resolve().parent.parent


def test_page_and_readme_name_the_new_effects():
    page = (ROOT / "shaker/static/index.html").read_text(encoding="utf8")
    assert "<h2>On foot and EVA</h2>" in page
    readme = (ROOT / ".github/README.md").read_text(encoding="utf8")
    for label in ("Explosions", "Incoming hits", "VTOL", "Turret", "G-force",
                  "Engine idle", "Jump landings", "Suit thrusters"):
        assert label in readme


def test_reference_block_matches_the_defaults():
    text = (ROOT / "docs/SHAKER.md").read_text(encoding="utf8")
    block = re.search(r'"reference": (\{.*?\})', text, re.S).group(1)
    assert json.loads(block) == DEFAULTS["reference"]


def test_version_and_notes():
    assert shaker.__version__.startswith("0.4.0")
    assert (ROOT / "docs/releases/0.4.0.md").is_file()
