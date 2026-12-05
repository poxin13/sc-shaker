from pathlib import Path

import shaker

ROOT = Path(__file__).resolve().parent.parent


def test_page_and_readme_name_the_new_effects():
    page = (ROOT / "shaker/static/index.html").read_text(encoding="utf8")
    assert "<h2>On foot and EVA</h2>" in page
    readme = (ROOT / ".github/README.md").read_text(encoding="utf8")
    for label in ("Explosions", "Hits taken", "VTOL", "Turret", "G-force",
                  "Engine idle", "Landings", "EVA thrusters"):
        assert label in readme


def test_version_and_notes():
    assert shaker.__version__ == "0.3.0"
    assert (ROOT / "docs/releases/0.3.0.md").is_file()
