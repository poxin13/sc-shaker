import json

from shaker.settings import Settings, EFFECTS


def test_old_settings_file_gets_new_effects(tmp_path):
    path = tmp_path / "shaker.json"
    path.write_text(json.dumps({"effects": {"impact": {"gain": 0.5, "on": True}}}), encoding="utf8")
    data = Settings(path).data
    assert data["effects"]["impact"]["gain"] == 0.5
    assert data["effects"]["explosion"] == {"gain": EFFECTS["explosion"]["gain"], "on": True}
