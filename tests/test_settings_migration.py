import json

from shaker.engine import HITS
from shaker.settings import DEFAULTS, Settings, EFFECTS


def test_old_settings_file_gets_new_effects(tmp_path):
    path = tmp_path / "shaker.json"
    path.write_text(json.dumps({"effects": {"impact": {"gain": 0.5, "on": True}}}), encoding="utf8")
    data = Settings(path).data
    assert data["effects"]["impact"]["gain"] == 0.5
    assert data["effects"]["explosion"] == {"gain": EFFECTS["explosion"]["gain"], "on": True}


def test_hits_taken_is_not_named_after_a_kind():
    """Effect and reference names stay in users' shaker.json for good, so the
    Hits taken effect does not borrow the name of the "hit" kind."""
    assert "hit" not in EFFECTS and EFFECTS["hit_taken"]["label"] == "Incoming hits"
    # ... and "hit_taken" (15, a distance) became "hit_damage" once hits were sized by damage
    assert not {"hit", "hit_taken"} & set(DEFAULTS["reference"]) and DEFAULTS["reference"]["hit_damage"] == 0.05


def test_every_hit_effect_has_a_sound():
    assert all(name in HITS for name, e in EFFECTS.items() if e["kind"] == "hit")
