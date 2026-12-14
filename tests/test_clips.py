import pytest

from rig import CLIP_NAMES, CLIPS_DIR, load_clip, replay

ALLOWED = {"t", "kind", "eventKey", "eventMeaning", "registered", "size", "count", "instances"}
SHIPS = {"ANVL_Hornet_F7CM_Mk2", "ANVL_Asgard"}


@pytest.mark.parametrize("name", CLIP_NAMES)
def test_clip_holds_only_post_events(name):
    records = load_clip(name)
    assert records
    assert all(set(r) <= ALLOWED and r["kind"] == "post_event" for r in records)
    assert 0.0 <= records[0]["t"] < 0.1
    assert all(a["t"] <= b["t"] for a, b in zip(records, records[1:]))
    strings = {f["value"] for r in records for inst in r["instances"] for f in inst
               if isinstance(f.get("value"), str)}
    assert strings <= SHIPS


def test_clips_stay_small():
    assert sum(p.stat().st_size for p in CLIPS_DIR.glob("*.jsonl.gz")) < 1_500_000


def test_rig_replays_a_clip(monkeypatch):
    rig = replay("g_burst", monkeypatch)
    # 19 shots from a turret's gun pair: each posts a small size and a big one that tops it up
    kicks = [s for _, s in rig.engine.fired("shipgun")]
    assert 19 <= len(kicks) <= 38 and sum(kicks) == pytest.approx(19.0, abs=0.05)
