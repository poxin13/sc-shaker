# D-BOX effects for 0.3.0 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add eight D-BOX effects and three fixes to SC Shaker, with the telemetry code split into a ship part and a character part and covered by tests built from the owner's recordings.

**Architecture:** `TelemetrySink` stays the entry point and keeps the cross-cutting state; it hands each event's properties to `ShipEffects` (`shaker/ship.py`) and `CharacterEffects` (`shaker/character.py`). Short clips cut from real recordings are replayed through the sink into a recording fake engine, first to freeze today's behaviour (the baseline), then to pin each new effect. New sounds reuse the engine's two kinds: one-shot hits (`HITS`) and levels on the shared carrier (`LEVEL_PITCH`).

**Tech Stack:** Python 3.13, numpy, pytest. No new dependencies.

**Spec:** `docs/superpowers/specs/2026-12-05-dbox-effects-design.md`

## Global Constraints

- Effects come from D-BOX data only (the properties `scapi.mapping.map_event` produces). Never the game log, never the telemetry service.
- No file under `scapi/` changes. New event names are added from `shaker/` at import time, as `shaker/telemetry.py` does today for events 5 and 6.
- Existing effects behave exactly as before, except the three fixes (quantum at a spawn, event 8, footsteps). The baseline test enforces this.
- One mono shaker: every new sound goes through the engine's `band()`, so it stays inside `band_low`..`band_high`.
- Fast tests must pass: `python -m pytest tests -q -m "not slow"` (150 today), as the release workflow runs them on windows-latest.
- A user's existing `shaker.json` keeps every setting; new effects and reference values appear with their defaults.
- Test clips hold `post_event` records only, with the keys `t, kind, eventKey, eventMeaning, registered, size, count, instances`, times rebased to start at 0, and no text other than ship names.
- Commit messages are plain sentences in the repo's style, with no trailers and no tool attribution. No file mentions any AI assistant.
- Nothing is pushed or tagged; the owner approves the release.

## Review Focus

1. **A game build that leaves a field out** (no `sc.impact.a`, no `sc.raw.e16.m39`, an event 12 without velocity): every handler falls back or does nothing, never raises (the gRPC worker thread would lose the event). Pinned in Task 12.
2. **A 0.2.1 settings file:** loads with every old value kept and the eight new effects at their defaults. Pinned in Task 5.
3. **Reload from the control page** copies `heart_rate` from the old sink to the new one; with it now living in `CharacterEffects`, the copy must still land. Pinned in Task 3.
4. **A crash frame's 37,000 m/s² acceleration** must not throw G-force to full or leave it stuck high. Pinned in Task 9.
5. **Seat changes in the middle of something** (VTOL half way, airborne in EVA, then sitting down): no phantom clunk or landing afterwards. Pinned in Tasks 7 and 10.

---

## File Structure

| File | Responsibility |
|---|---|
| `tools/cut_clip.py` (new) | Cut a time window from a recording into a privacy-safe gzipped clip |
| `tests/data/clips/*.jsonl.gz` (new) | The clips |
| `tests/data/clips/baseline.json` (new) | Today's triggers and level traces per clip |
| `tests/rig.py` (new) | `FakeEngine`, `Rig` (hand-built events with a fake clock), `replay()`, property builders |
| `tests/test_clips.py` (new) | Clip privacy and size checks |
| `tests/test_baseline.py` (new) | Replayed clips still match the baseline for unchanged effects |
| `tests/test_ship_effects.py`, `tests/test_character_effects.py` (new) | One test group per effect |
| `shaker/signals.py` (new) | `mag()`, `unit()`, shared by both parts |
| `shaker/ship.py` (new) | `ShipEffects`: vehicle frame, collisions, quantum, wormhole, power, gear, seat, decoupling, explosions, hits taken, VTOL, turret, G-force, idle |
| `shaker/character.py` (new) | `CharacterEffects`: footsteps, heartbeat, landings, EVA thrusters |
| `shaker/telemetry.py` | `TelemetrySink`: entry point, seat state, vehicle name, weapons (ship guns, missiles, hand-held: one shared shot limiter), delegation, notes |
| `shaker/settings.py`, `shaker/engine.py` | New effect entries, reference values, recipes, pitches |
| `shaker/app.py` | `RELOADABLE` gains the new modules |
| `shaker/static/index.html`, `.github/README.md`, `docs/SHAKER.md`, `docs/releases/0.3.0.md`, `shaker/__init__.py` | Page heading, docs, version |

**Ruling (weapons):** the spec lists ship guns and missiles under the ship part. They stay in `TelemetrySink` with hand-held weapons, because ship guns and hand-held recoil share one shot limiter (`_last_shot`) and the seated test. Moving one side would change behaviour or need shared state for no gain.

---

### Task 1: Recording clips and the test rig

**Files:**
- Create: `tools/cut_clip.py`, `tests/rig.py`, `tests/test_clips.py`, `tests/data/clips/*.jsonl.gz`

**Interfaces:**
- Produces (used by every later task):
  - `tools/cut_clip.py SOURCE START END OUT`: reads `SOURCE` (a recording), keeps `post_event` records whose time since the recording's first `post_event` is in `[START, END]`, keeps only the allowed keys, sets `t` to seconds since `START` (6 decimals), writes gzipped JSON lines to `OUT`, prints the record count and every distinct string value found in field values.
  - `tests/rig.py`:
    - `class FakeEngine`: `trigger(effect, strength=1.0, variant=None)`, `set_level(effect, level)`; records `triggers: list[tuple[float, str, float, str | None]]` (t, effect, strength, variant) and `levels: dict[str, list[tuple[float, float]]]` (every call), stamped with the rig clock in seconds since start.
    - `FakeEngine.fired(effect) -> list[tuple[float, float]]` (t, strength) and `FakeEngine.level_at(effect, t) -> float` (the last level set at or before `t`, 0.0 if none).
    - `class Rig(monkeypatch, settings: dict | None = None)`: patches `time.monotonic` to `1000.0 + rig.t`, builds `TelemetrySink(FakeEngine, settings or deepcopy(DEFAULTS))`; `rig.t: float`, `rig.engine`, `rig.sink`, `rig.send(props: dict, dt: float = 1/60)` (advance the clock by `dt`, then `sink.update(props)`), `rig.wait(seconds)`.
    - `rig` pytest fixture (in `tests/rig.py`, imported by `tests/conftest.py`).
    - `clip_path(name) -> Path`, `load_clip(name) -> list[dict]`, `replay(name, monkeypatch, settings=None) -> Rig` (sets `rig.t` to each record's `t` and calls `sink.update(map_event(record))`).
    - Property builders returning flat dicts with the names `map_event` produces:
      `ship_frame(demand=0.0, actual=0.0, speed=0.0, turn=0.0, orientation=(0.1, 0.2, 0.3), power=1, gear=None, vtol=None)` (sets `sc.vehicle.accel`, `accel_alt` = demand, `angular_velocity` = actual, `velocity` = speed, `vec35` = turn, `orientation` as `.x/.y/.z`, `vec34`/`vec39` = 0, plus `sc.raw.e3.m4`, and `sc.raw.e3.m92` / `sc.raw.e3.m42` when given);
      `impact(intensity=1.0, vector=6.0)` (`sc.impact.count`, `sc.impact.vector.y`, and `sc.impact.a` unless intensity is None);
      `actor(off_ground=0, vz=0.0, mode=0, push=0.0, zero_g=0)` (`sc.raw.e12.m39`, `sc.raw.e12.m9.x/y/z`, `sc.raw.e12.m45`, `sc.raw.e12.m42.x/y/z`, `sc.raw.e12.m40`);
      `footstep(down=True, strength=0.8)` (`sc.actor.footstep.count`, `sc.raw.e16.m39` = 0 if down else 1, `sc.raw.e16.m40`);
      `hit(size)` (`sc.hit_taken.count`, `sc.raw.e7.m38.x` = size) and `turret(rate)` (`sc.raw.e11.m38.z` = rate). (`sc.hit_taken.count` only appears in real data once Task 6 adds event 7 to `PULSE_EVENTS`.)

- [ ] **Step 1: Write `tools/cut_clip.py`** as specified above (standard library only: `json`, `gzip`, `argparse`).

- [ ] **Step 2: Cut the clips.** Sources are in `%LOCALAPPDATA%\SC Shaker\data\captures`. Run `python tools/cut_clip.py <source> <start> <end> tests/data/clips/<name>.jsonl.gz` for each:

| name | source | start | end |
|---|---|---|---|
| hum_spawn | session-20261204-234922.jsonl | 3.5 | 7.5 |
| a_spawn | session-20261204-234110.jsonl | 0 | 4 |
| a_turn | session-20261204-234110.jsonl | 70 | 77 |
| missile_spawn | session-20261204-235314.jsonl | 0 | 3 |
| missile_hit | session-20261204-235314.jsonl | 18.5 | 21 |
| b_boom1 | session-20261204-234608.jsonl | 59.8 | 61.5 |
| b_boom2 | session-20261204-234608.jsonl | 66 | 67.5 |
| b_hits | session-20261204-234608.jsonl | 70 | 73 |
| c_ladder | session-20261204-235608.jsonl | 7 | 12.8 |
| c_eva | session-20261204-235608.jsonl | 24.8 | 33 |
| d_walk | session-20261204-235927.jsonl | 4.4 | 8.6 |
| d_jumps | session-20261204-235927.jsonl | 20 | 28.5 |
| d_drop | session-20261204-235927.jsonl | 35.4 | 37 |
| f_vtol | session-20261205-000049.jsonl | 1.5 | 22.5 |
| g_seat | session-20261205-000153.jsonl | 12.3 | 13.5 |
| g_turn | session-20261205-000153.jsonl | 18 | 23 |
| g_fast | session-20261205-000153.jsonl | 45 | 47 |
| g_burst | session-20261205-000153.jsonl | 61 | 63.5 |
| j_ship_jump | session-20261205-000648.jsonl | 5.2 | 7 |
| j_eva_land | session-20261205-000648.jsonl | 46 | 48 |

The only strings printed must be `ANVL_Hornet_F7CM_Mk2` or `ANVL_Asgard` (or none). Open two clips with `gzip -dc` and read a few records yourself.

- [ ] **Step 3: Write `tests/rig.py`** with the interfaces above, and add `from rig import rig  # noqa: F401` to `tests/conftest.py`.

- [ ] **Step 4: Write `tests/test_clips.py`**

```python
ALLOWED = {"t", "kind", "eventKey", "eventMeaning", "registered", "size", "count", "instances"}
SHIPS = {"ANVL_Hornet_F7CM_Mk2", "ANVL_Asgard"}

@pytest.mark.parametrize("name", CLIP_NAMES)          # every *.jsonl.gz in tests/data/clips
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
    assert len(rig.engine.fired("shipgun")) == 19
```

- [ ] **Step 5: Run** `python -m pytest tests/test_clips.py -v`. Expected: all pass (the replay test passes against today's code: G's burst gives 19 ship gun kicks).

- [ ] **Step 6: Commit**

```bash
git add tools/cut_clip.py tests/rig.py tests/conftest.py tests/test_clips.py tests/data/clips
git commit -m "Recording clips and a test rig for the telemetry"
```

---

### Task 2: Baseline of today's sink

**Files:**
- Create: `tests/test_baseline.py`, `tests/data/clips/baseline.json`

**Interfaces:**
- Consumes: `replay()`, `FakeEngine` (Task 1).
- Produces: `BASELINE_EFFECTS: set[str]` in `tests/test_baseline.py`, starting as all 14 effects in `shaker.settings.EFFECTS` today. Later tasks remove an effect from it, with a comment, when they change it on purpose.

- [ ] **Step 1: Write `tests/test_baseline.py`**

`summarize(engine) -> dict`: `{"triggers": [[round(t, 3), effect, round(strength, 4), variant], ...], "levels": {effect: [[round(t, 3), round(level, 4)], ...]}}`, where a level entry is kept only when its rounded value differs from the previous kept entry for that effect.

```python
@pytest.mark.parametrize("name", CLIP_NAMES)
def test_clip_matches_baseline(name, monkeypatch):
    got = summarize(replay(name, monkeypatch).engine)
    if os.environ.get("SC_SHAKER_WRITE_BASELINE"):
        write_entry(name, got)                 # merges into baseline.json
        pytest.skip("baseline written")
    want = load_baseline()[name]
    assert only(got, BASELINE_EFFECTS) == only(want, BASELINE_EFFECTS)
```

`only(summary, effects)` keeps the triggers and level traces of those effects.

- [ ] **Step 2: Write the baseline from today's code:** `SC_SHAKER_WRITE_BASELINE=1 python -m pytest tests/test_baseline.py -q` (PowerShell: `$env:SC_SHAKER_WRITE_BASELINE=1`, then remove it).

- [ ] **Step 3: Check it holds what today's code is known to do:** hum_spawn, a_spawn and missile_spawn each contain a `quantum` trigger (the spawn hum bug); missile_hit contains an `impact` trigger at strength 0.3; g_burst has 19 `shipgun` triggers.

- [ ] **Step 4: Run** `python -m pytest tests/test_baseline.py -q` with the variable unset. Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add tests/test_baseline.py tests/data/clips/baseline.json
git commit -m "Record what today's telemetry plays for each clip"
```

---

### Task 3: Split the sink into ship and character parts

**Files:**
- Create: `shaker/signals.py`, `shaker/ship.py`, `shaker/character.py`
- Modify: `shaker/telemetry.py`, `shaker/app.py:41-42` and the `reload()` docstring
- Test: `tests/test_split.py`

**Interfaces:**
- Produces:
  - `shaker/signals.py`: `mag(props: dict, base: str) -> float | None` and `unit(value: float, full: float, dead: float = 0.0, curve: float = 1.0) -> float` (today's `_mag` and `_unit`, unchanged), `VECTOR_ENDS = (".x", ".y", ".z")`.
  - `shaker/ship.py`: `class ShipEffects(engine, settings)` with `update(props: dict, now: float) -> None`. It holds everything in today's sink about the seat gap, frame time, thrust, speed, maneuver, quantum, collisions and spike wait, wormhole, power, gear, the event 8 impact, the seat transition and decoupling, with today's constants and order. Attributes later tasks use: `_qt`, `_over`, `_spike`, `_last_jolt`, `_jolt`, `_power`, `_frame`, `jolted(now)` (today's `_jolted`).
  - `shaker/character.py`: `class CharacterEffects(engine, settings)` with `update(props: dict, now: float, seated: bool) -> None` and attribute `heart_rate: float | None`. It holds footsteps and heartbeat.
  - `TelemetrySink` keeps `update`, `status`, `forward`, `events`, `last_event`, `vehicle`, `in_vehicle_until`, the weapons block, and gains `ship: ShipEffects`, `character: CharacterEffects`, and `heart_rate` as a property (getter and setter) over `character.heart_rate`.
  - `shaker.app.RELOADABLE == (settings_mod, engine_mod, signals_mod, ship_mod, character_mod, telemetry_mod, audio_mod)`.

`TelemetrySink.update(props)` order: count the event; if `"sc.vehicle.accel.x"` is in props set `in_vehicle_until = now + 1.0`; `ship.update(props, now)`; the vehicle name; `seated = now < in_vehicle_until`; the weapons block; `character.update(props, now, seated)`; `forward`. The notes docstring stays at the top of `telemetry.py`.

- [ ] **Step 1: Write the failing tests** in `tests/test_split.py`

```python
def test_heart_rate_lives_in_the_character_part(rig):
    rig.sink.heart_rate = 88.0              # what App.reload() does to a new sink
    assert rig.sink.character.heart_rate == 88.0
    rig.send({"sc.actor.heart_rate": 61.0})
    assert rig.sink.heart_rate == 61.0

def test_reload_covers_the_new_modules():
    from shaker import app, character, ship, signals, telemetry
    order = [m.__name__ for m in app.RELOADABLE]
    for mod in (signals, ship, character):
        assert order.index(mod.__name__) < order.index(telemetry.__name__)
```

- [ ] **Step 2: Run** `python -m pytest tests/test_split.py -v`. Expected: FAIL (no `character` attribute, modules missing).

- [ ] **Step 3: Do the split** as described in the Interfaces block. Move code; change no logic, constants or trigger order.

- [ ] **Step 4: Run** `python -m pytest tests -q -m "not slow"`. Expected: all pass, including every `test_clip_matches_baseline` case unchanged.

- [ ] **Step 5: Commit**

```bash
git add shaker/signals.py shaker/ship.py shaker/character.py shaker/telemetry.py shaker/app.py tests/test_split.py
git commit -m "Split the telemetry into a ship part and a character part"
```

---

### Task 4: No quantum hum at an Arena Commander spawn

**Files:**
- Modify: `shaker/ship.py` (the quantum freeze check)
- Test: `tests/test_ship_effects.py`, `tests/test_baseline.py`

**Interfaces:**
- Consumes: `Rig`, `ship_frame` (Task 1); `ShipEffects` (Task 3).

- [ ] **Step 1: Write the failing tests**

```python
def test_all_zero_freeze_is_not_quantum(rig):
    for _ in range(40):
        rig.send(ship_frame(orientation=(0.0, 0.0, 0.0), power=1))
    assert rig.engine.fired("quantum") == []
    assert rig.engine.level_at("quantum", rig.t) == 0.0

def test_freeze_after_flying_is_quantum(rig):
    for i in range(30):
        rig.send(ship_frame(speed=100.0 + i, demand=20.0))
    for _ in range(30):
        rig.send(ship_frame(speed=0.0, demand=20.0))   # identical frames, speed exactly 0
    assert len(rig.engine.fired("quantum")) == 1
    assert rig.engine.level_at("quantum", rig.t) == 1.0

def test_sitting_down_mid_jump_still_hums(rig):
    rig.wait(2.0)                                     # longer than SEAT_GAP: a new seat
    for _ in range(30):
        rig.send(ship_frame(speed=0.0, demand=20.0))
    assert len(rig.engine.fired("quantum")) == 1

@pytest.mark.parametrize("name", ["hum_spawn", "a_spawn", "missile_spawn"])
def test_spawn_clips_play_no_quantum(name, monkeypatch):
    e = replay(name, monkeypatch).engine
    assert e.fired("quantum") == [] and not any(l for _, l in e.levels.get("quantum", []))
```

- [ ] **Step 2: Run** `python -m pytest tests/test_ship_effects.py -v`. Expected: the all-zero test and the three clip tests FAIL; the other two pass.

- [ ] **Step 3: Implement.** In the freeze check, count a frame as frozen only when `vectors == self._qt_frame and speed == 0.0 and any(vectors)`.

- [ ] **Step 4: Remove `"quantum"` from `BASELINE_EFFECTS`** with the comment `# 0.3.0: no quantum at a spawn (all-zero freeze)`.

- [ ] **Step 5: Run** `python -m pytest tests -q -m "not slow"`. Expected: all pass.

- [ ] **Step 6: Commit**

```bash
git add shaker/ship.py tests/test_ship_effects.py tests/test_baseline.py
git commit -m "No quantum hum when a ship spawns with all-zero data"
```

---

### Task 5: Explosions

**Files:**
- Modify: `shaker/settings.py` (`EFFECTS`), `shaker/engine.py` (`HITS`), `shaker/ship.py` (event 8)
- Test: `tests/test_ship_effects.py`, `tests/test_settings_migration.py`, `tests/test_baseline.py`

**Interfaces:**
- Produces: effect `"explosion"` (kind hit, group ship, label "Explosions", gain 0.70, on; hint "A deep boom when a missile or a ship blows up near you, at the strength the game reports."), placed in `EFFECTS` right after `"missile"`. Constants in `ship.py`: `BOOM_GAP = 0.5`, `BOOM_GROW = 0.25`, `CRASH_LINK = 0.15`.

The final `EFFECTS` order, for this and later tasks: shipgun, missile, explosion, impact, hit, thrust, speed, maneuver, gforce, idle, quantum, wormhole, power, gear, vtol, turret, ship, weapon, footstep, landing, eva, heartbeat.

Event 8 rule: `strength = max(0.3, sc.impact.a)` if present, else today's (1.0 without a vector, else `max(0.3, unit(|vector|, reference.impact))`). If a collision spike is under way (`_over > 0`), raise the pending spike: `_spike = max(_spike, strength)`. Else if a collision played within `CRASH_LINK` s, top up Impacts as `jolted` does (trigger `"impact"` with `strength - _jolt` when stronger). Otherwise it is an explosion: a new `"explosion"` trigger when more than `BOOM_GAP` s since the last boom; within `BOOM_GROW` s, a stronger one triggers the difference; anything else is dropped.

- [ ] **Step 1: Write the failing tests**

```python
def test_old_settings_file_gets_new_effects(tmp_path):
    path = tmp_path / "shaker.json"
    path.write_text(json.dumps({"effects": {"impact": {"gain": 0.5, "on": True}}}), encoding="utf8")
    data = Settings(path).data
    assert data["effects"]["impact"]["gain"] == 0.5
    assert data["effects"]["explosion"] == {"gain": EFFECTS["explosion"]["gain"], "on": True}

def test_explosion_sized_by_intensity(rig):
    rig.send(impact(intensity=1.0, vector=2.0))
    assert [s for _, s in rig.engine.fired("explosion")] == [1.0]
    assert rig.engine.fired("impact") == []

def test_explosion_floor_and_fallback(rig):
    rig.send(impact(intensity=0.1)); rig.wait(1.0)
    rig.send(impact(intensity=None, vector=5.0))
    assert [s for _, s in rig.engine.fired("explosion")] == pytest.approx([0.3, 0.5])

def test_cluster_plays_one_boom(rig):
    for x in (1.0, 1.0, 0.6):
        rig.send(impact(intensity=x), dt=0.09)
    assert [s for _, s in rig.engine.fired("explosion")] == [1.0]

def test_stronger_event_tops_up(rig):
    rig.send(impact(intensity=0.4)); rig.send(impact(intensity=0.6), dt=0.1)
    assert [s for _, s in rig.engine.fired("explosion")] == pytest.approx([0.4, 0.2])

def test_event8_with_a_collision_belongs_to_it(rig):
    # Moving, so the frame after the spike is not mistaken for the quantum
    # drive's all-zero frame. actual=600 alone would play at about 0.65.
    for _ in range(10):
        rig.send(ship_frame(speed=50.0))
    rig.send(ship_frame(actual=600.0, speed=50.0))   # one-frame collision spike
    rig.send(impact(intensity=1.0), dt=0.005)        # arrives while the spike is under way
    rig.send(ship_frame(speed=50.0))                  # spike over: impact plays
    rig.send(impact(intensity=1.0), dt=0.1)          # within CRASH_LINK of it
    assert rig.engine.fired("explosion") == []
    assert rig.engine.fired("impact")[0][1] == pytest.approx(1.0)   # raised by the event
    assert sum(s for _, s in rig.engine.fired("impact")) == pytest.approx(1.0)

def test_missile_hit_plays_full_strength(monkeypatch):
    e = replay("missile_hit", monkeypatch).engine
    assert max(s for _, s in e.fired("explosion")) == pytest.approx(1.0)
    assert e.fired("impact") == []

def test_b_clusters(monkeypatch):
    assert [s for _, s in replay("b_boom1", monkeypatch).engine.fired("explosion")] == [1.0]
    two = [s for _, s in replay("b_boom2", monkeypatch).engine.fired("explosion")]
    assert two == pytest.approx([0.408, 0.166], abs=0.002)
```

- [ ] **Step 2: Run** `python -m pytest tests/test_ship_effects.py tests/test_settings_migration.py -v`. Expected: the new tests FAIL (no `explosion` effect).

- [ ] **Step 3: Implement.** Add the effect, the `HITS["explosion"]` recipe `[(0.00, 50.0, 24.0, 0.120, 0.450, 1.00), (0.05, 34.0, 26.0, 0.300, 0.600, 0.60)]`, and the event 8 rule in `ShipEffects`.

- [ ] **Step 4: Remove `"impact"` from `BASELINE_EFFECTS`**: `# 0.3.0: event 8 plays as Explosions (no clip holds a collision)`.

- [ ] **Step 5: Run** `python -m pytest tests -q -m "not slow"`. Expected: all pass.

- [ ] **Step 6: Commit**

```bash
git add shaker/settings.py shaker/engine.py shaker/ship.py tests
git commit -m "Explosions: event 8 as its own boom, at the game's intensity"
```

---

### Task 6: Hits taken

**Files:**
- Modify: `shaker/telemetry.py` (mapping tables), `shaker/settings.py`, `shaker/engine.py`, `shaker/ship.py`
- Test: `tests/test_ship_effects.py`

**Interfaces:**
- Produces: `mapping.PULSE_EVENTS[7] = "sc.hit_taken"` and `mapping.EVENT_NAMES.update({7: "hit_taken", 11: "turret"})`, next to the existing 5/6 update. Effect `"hit"` (hit, ship, "Hits taken", gain 0.40, on; hint "A dull thud each time your ship is shot."). `reference["hit"] = 15.0`. `ship.py`: `HIT_GAP = 0.07`.

Rule: on `sc.hit_taken.count`, `size = mag(props, "sc.raw.e7.m38")`; strength `max(0.25, unit(size, reference.hit))` (1.0 if the vector is missing); trigger only when at least `HIT_GAP` s since the last hit that played.

- [ ] **Step 1: Write the failing tests**

```python
def test_hit_strength(rig):
    rig.send(hit(15.0)); rig.send(hit(3.0), dt=0.2)
    assert [s for _, s in rig.engine.fired("hit")] == pytest.approx([1.0, 0.25])

def test_fast_hits_are_thinned(rig):
    for _ in range(8):                      # every 0.03 s: plays the 1st, 4th and 7th
        rig.send(hit(10.0), dt=0.03)
    times = [t for t, _ in rig.engine.fired("hit")]
    assert len(times) == 3 and all(b - a >= 0.07 - 1e-9 for a, b in zip(times, times[1:]))

def test_b_hits_burst(monkeypatch):
    # 22 hits in about 2 s, many arriving in pairs closer than 0.07 s: 11 thuds.
    fired = replay("b_hits", monkeypatch).engine.fired("hit")
    assert 10 <= len(fired) <= 12
    assert all(0.25 <= s <= 1.0 for _, s in fired)
```

- [ ] **Step 2: Run** `python -m pytest tests/test_ship_effects.py -v`. Expected: the three FAIL.

- [ ] **Step 3: Implement**, with `HITS["hit"] = [(0.00, 46.0, 30.0, 0.040, 0.090, 1.00)]`.

- [ ] **Step 4: Run** `python -m pytest tests -q -m "not slow"`. Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add shaker tests
git commit -m "Hits taken: a thud for each hit on your ship"
```

---

### Task 7: VTOL

**Files:**
- Modify: `shaker/settings.py`, `shaker/engine.py` (`HITS`, `LEVEL_PITCH`, colour in `_synth`), `shaker/ship.py`
- Test: `tests/test_ship_effects.py`, `tests/test_engine_levels.py`

**Interfaces:**
- Produces: effect `"vtol"` (level, ship, "VTOL", gain 0.30, on; hint "A motor whir while the engines swing for VTOL, and a clunk as they lock."). `HITS["vtol"] = [(0.00, 50.0, 32.0, 0.040, 0.100, 0.90)]`. `LEVEL_PITCH["vtol"] = (36.0, 6.0)`; in `_synth` its colour is `_colour(0.25)`. `ship.py`: `VTOL_MAX = 12.0`, `VTOL_STILL = 0.25`.

Rule, on `sc.raw.e3.m42` = v: travelling when `0.01 < v < 0.99`. Track when it left an end and when the value last changed. Level 1.0 while travelling, changed within `VTOL_STILL` s and left the end under `VTOL_MAX` s ago; otherwise 0.0; set every frame that carries the field. Trigger `"vtol"` at 1.0 when v reaches `<= 0.01` or `>= 0.99` from travelling. The seat-change reset clears this state, so the first value after a reset never clunks.

- [ ] **Step 1: Write the failing tests**

```python
def _ramp(rig, a, b, seconds=3.2):
    n = int(seconds * 60)
    for i in range(1, n + 1):
        rig.send(ship_frame(vtol=a + (b - a) * i / n))

def test_vtol_whirs_then_clunks(rig):
    rig.send(ship_frame(vtol=0.0))
    _ramp(rig, 0.0, 1.0)
    assert len(rig.engine.fired("vtol")) == 1
    assert rig.engine.level_at("vtol", rig.t - 1.0) == 1.0
    rig.send(ship_frame(vtol=1.0))
    assert rig.engine.level_at("vtol", rig.t) == 0.0

def test_vtol_parked_half_way_goes_quiet(rig):
    rig.send(ship_frame(vtol=0.0)); _ramp(rig, 0.0, 0.5, 1.6)
    for _ in range(60):
        rig.send(ship_frame(vtol=0.5))
    assert rig.engine.level_at("vtol", rig.t) == 0.0 and rig.engine.fired("vtol") == []

def test_vtol_whir_is_capped(rig):
    rig.send(ship_frame(vtol=0.0))
    for i in range(13 * 60):                 # a value that never settles, for 13 s
        rig.send(ship_frame(vtol=0.5 + 0.2 * math.sin(i / 10)))
    assert rig.engine.level_at("vtol", rig.t) == 0.0

def test_new_seat_does_not_clunk(rig):
    rig.send(ship_frame(vtol=0.4)); rig.wait(2.0)
    rig.send(ship_frame(vtol=1.0))
    assert rig.engine.fired("vtol") == []

def test_f_vtol_clip(monkeypatch):
    e = replay("f_vtol", monkeypatch).engine
    assert len(e.fired("vtol")) == 4
    for t in (2.5, 8.0, 14.0, 18.5):            # clip time; all inside a travel
        assert e.level_at("vtol", t) == 1.0
    for t in (5.5, 11.5, 20.8):
        assert e.level_at("vtol", t) == 0.0
```

In `tests/test_engine_levels.py` add `{"vtol": 1.0}` to `test_nothing_above_the_band`'s parameters (id `"vtol"`).

- [ ] **Step 2: Run** `python -m pytest tests/test_ship_effects.py tests/test_engine_levels.py -v`. Expected: the new tests FAIL.

- [ ] **Step 3: Implement.**

- [ ] **Step 4: Run** `python -m pytest tests -q -m "not slow"`. Expected: all pass (the level tests that loop over `engine.LEVELS` now include `vtol`).

- [ ] **Step 5: Commit**

```bash
git add shaker tests
git commit -m "VTOL: a whir while the engines swing, a clunk as they lock"
```

---

### Task 8: Turret turning

**Files:**
- Modify: `shaker/settings.py`, `shaker/engine.py`, `shaker/ship.py`
- Test: `tests/test_ship_effects.py`, `tests/test_engine_levels.py`

**Interfaces:**
- Produces: effect `"turret"` (level, ship, "Turret turning", gain 0.30, on; hint "A motor hum that follows how fast you turn a turret."). `reference["turret_rate"] = 1.4`. `LEVEL_PITCH["turret"] = (40.0, 8.0)`; colour `_colour(0.20)`.

Rule: when `sc.raw.e11.m38` is present, `set_level("turret", unit(mag, reference.turret_rate, dead=0.05))`. Nothing otherwise (the engine's stale timeout fades it).

- [ ] **Step 1: Write the failing tests**

```python
@pytest.mark.parametrize("rate, level", [(1.4, 1.0), (0.45, 0.2963), (0.002, 0.0)])
def test_turret_level(rig, rate, level):
    rig.send(turret(rate))
    assert rig.engine.level_at("turret", rig.t) == pytest.approx(level, abs=1e-3)

def test_turret_clips(monkeypatch):
    slow = [l for _, l in replay("g_turn", monkeypatch).engine.levels["turret"]]
    assert 0.25 < float(np.median(slow)) < 0.35
    assert max(l for _, l in replay("g_fast", monkeypatch).engine.levels["turret"]) > 0.95
    assert max(l for _, l in replay("g_seat", monkeypatch).engine.levels["turret"]) < 0.01
    assert "turret" not in replay("d_walk", monkeypatch).engine.levels
```

Add `{"turret": 1.0}` to `test_nothing_above_the_band` (id `"turret"`).

- [ ] **Step 2: Run** the two test files. Expected: the new tests FAIL.

- [ ] **Step 3: Implement.**

- [ ] **Step 4: Run** `python -m pytest tests -q -m "not slow"`. Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add shaker tests
git commit -m "Turret turning: a motor hum that follows the turn rate"
```

---

### Task 9: G-force and Engine idle

**Files:**
- Modify: `shaker/settings.py`, `shaker/engine.py`, `shaker/ship.py`
- Test: `tests/test_ship_effects.py`, `tests/test_engine_levels.py`

**Interfaces:**
- Produces: effects `"gforce"` (level, ship, "G-force", gain 0.25, **off**; hint "A heavy rumble while hard turns and burns press you into the seat.") and `"idle"` (level, ship, "Engine idle", gain 0.12, **off**; hint "A low, steady hum while the ship is powered."). `reference["gforce"] = 200.0`. `LEVEL_PITCH["gforce"] = (24.0, 6.0)`, `LEVEL_PITCH["idle"] = (26.0, 0.0)`; both plain tone. `ship.py`: `GFORCE_TAU = 0.3`.

G-force rule, on each vehicle frame, after the collision code: skip the sample while `0 < _over <= SPIKE_FRAMES` (a possible collision); otherwise `sample = min(actual, 4 * reference.gforce)`, smoothed `g += (sample - g) * (1 - exp(-_frame / GFORCE_TAU))`. During quantum travel `g = 0`. `set_level("gforce", unit(g, reference.gforce, dead=30.0))`.

Idle rule, on each vehicle frame, after the power block (so the frame's own power value counts): `set_level("idle", 1.0 if _power and not _qt else 0.0)`. **Ruling:** it does not ease off under thrust (the spec left this open). It is off by default, and thrust and speed already sit on the same tone.

- [ ] **Step 1: Write the failing tests**

```python
def test_sustained_turn_is_full_g(rig):
    for _ in range(90):                     # 1.5 s: five time constants
        rig.send(ship_frame(demand=200.0, actual=200.0, speed=150.0))
    assert rig.engine.level_at("gforce", rig.t) > 0.95

def test_crash_frame_does_not_throw_g(rig):
    for i in range(30):
        rig.send(ship_frame(speed=100.0 + i))
    rig.send(ship_frame(actual=37000.0, speed=130.0))
    for i in range(30):
        rig.send(ship_frame(speed=130.0 - i))
    assert max(l for _, l in rig.engine.levels["gforce"]) < 0.05

def test_long_push_is_clamped_not_stuck(rig):
    for _ in range(120):
        rig.send(ship_frame(actual=5000.0, demand=5000.0, speed=200.0))
    assert rig.engine.level_at("gforce", rig.t) == 1.0
    for _ in range(120):
        rig.send(ship_frame(speed=200.0))
    assert rig.engine.level_at("gforce", rig.t) < 0.05

def test_idle_follows_power(rig):
    rig.send(ship_frame(power=1)); assert rig.engine.level_at("idle", rig.t) == 1.0
    rig.send(ship_frame(power=0)); assert rig.engine.level_at("idle", rig.t) == 0.0

def test_clips(monkeypatch):
    assert max(l for _, l in replay("a_turn", monkeypatch).engine.levels["gforce"]) > 0.9
    spawn = replay("a_spawn", monkeypatch).engine
    assert spawn.level_at("idle", 3.9) == 1.0 and spawn.level_at("gforce", 3.9) == 0.0
```

Add `{"gforce": 1.0, "idle": 1.0}` to `test_nothing_above_the_band` (id `"gforce+idle"`), plus `test_idle_is_steady`: `swing(envelope(play(clock, {"idle": 1.0}))) < 0.03`, and `test_idle_under_thrust_does_not_beat`: `swing(envelope(play(clock, {"thrust": 1.0, "idle": 1.0}))) < 0.10`.

- [ ] **Step 2: Run** the two test files. Expected: the new tests FAIL.

- [ ] **Step 3: Implement.**

- [ ] **Step 4: Run** `python -m pytest tests -q -m "not slow"`. Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add shaker tests
git commit -m "G-force and Engine idle, both off by default"
```

---

### Task 10: Landings

**Files:**
- Modify: `shaker/settings.py`, `shaker/engine.py`, `shaker/character.py`
- Test: `tests/test_character_effects.py`

**Interfaces:**
- Produces: effect `"landing"` (hit, foot, "Landings", gain 0.50, on; hint "A thump when you land after a jump or a fall, harder the further you fell."). `reference["landing"] = 12.0`. `HITS["landing"] = [(0.00, 54.0, 28.0, 0.060, 0.180, 1.00)]`. `character.py`: `LAND_MIN = 1.5`.

Rule, on event 12 (`sc.raw.e12.m39` present): when the previous value was 1, this one is 0, and not `seated`: `speed = max(0.0, -sc.raw.e12.m9.z)` (0 if missing). If `speed >= LAND_MIN`, trigger `"landing"` at `0.25 + 0.75 * unit(speed, reference.landing, dead=LAND_MIN)`. While seated, the remembered value is reset to 0. **Ruling (zero-g):** the vertical speed is used in every case; no recording has a zero-g touchdown, since m39 stays 1 throughout EVA.

- [ ] **Step 1: Write the failing tests**

```python
def expected(v):
    return 0.25 + 0.75 * min(1.0, (v - 1.5) / 10.5)

@pytest.mark.parametrize("vz, plays", [(-0.9, False), (-1.6, True), (-12.0, True)])
def test_landing_threshold_and_size(rig, vz, plays):
    rig.send(actor(off_ground=1, vz=vz)); rig.send(actor(off_ground=0, vz=vz))
    fired = rig.engine.fired("landing")
    assert (len(fired) == 1) == plays
    if plays:
        assert fired[0][1] == pytest.approx(expected(-vz), abs=1e-6)

def test_eva_then_seat_then_stand_does_not_land(rig):
    rig.send(actor(off_ground=1, vz=-5.0, mode=2, zero_g=1))
    for _ in range(10):
        rig.send(ship_frame()); rig.send(actor(off_ground=0, vz=0.0))
    rig.wait(2.0); rig.send(actor(off_ground=0))
    assert rig.engine.fired("landing") == []

@pytest.mark.parametrize("name, speeds", [
    ("d_jumps", [3.28, 3.27, 3.30]), ("d_drop", [7.49]), ("d_walk", []),
    ("j_ship_jump", [8.47]), ("j_eva_land", [11.77]),
    ("c_ladder", [2.12, 2.04, 1.77, 7.49]),
])
def test_landing_clips(name, speeds, monkeypatch):
    got = [s for _, s in replay(name, monkeypatch).engine.fired("landing")]
    assert got == pytest.approx([expected(v) for v in speeds], abs=0.01)
```

- [ ] **Step 2: Run** `python -m pytest tests/test_character_effects.py -v`. Expected: FAIL.

- [ ] **Step 3: Implement.**

- [ ] **Step 4: Run** `python -m pytest tests -q -m "not slow"`. Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add shaker tests
git commit -m "Landings: a thump sized by how fast you fell"
```

---

### Task 11: EVA thrusters

**Files:**
- Modify: `shaker/settings.py`, `shaker/engine.py`, `shaker/character.py`
- Test: `tests/test_character_effects.py`, `tests/test_engine_levels.py`

**Interfaces:**
- Produces: effect `"eva"` (level, foot, "EVA thrusters", gain 0.30, on; hint "A soft rumble while your suit's thrusters push, stronger when they brake."). `reference["eva_thrust"] = 12.0`. `LEVEL_PITCH["eva"] = (44.0, 6.0)`; plain tone. `character.py`: `EVA_CURVE = 0.6`.

Rule, on event 12: `level = unit(mag(sc.raw.e12.m42), reference.eva_thrust, dead=0.5, curve=EVA_CURVE)` when `sc.raw.e12.m45 == 2`, else 0.0; `set_level("eva", level)`.

- [ ] **Step 1: Write the failing tests**

```python
def test_eva_level(rig):
    rig.send(actor(mode=2, push=3.5, off_ground=1, zero_g=1))
    assert rig.engine.level_at("eva", rig.t) == pytest.approx((3.0 / 11.5) ** 0.6, abs=1e-3)
    rig.send(actor(mode=0, push=5.0))
    assert rig.engine.level_at("eva", rig.t) == 0.0

def test_c_eva_clip(monkeypatch):
    e = replay("c_eva", monkeypatch).engine     # clip t = recording t - 24.8
    assert e.level_at("eva", 2.2) == pytest.approx(0.45, abs=0.05)   # thrusting
    assert e.level_at("eva", 5.2) == 0.0                              # coasting
    assert e.level_at("eva", 7.0) > 0.8                               # braking
```

Add `{"eva": 1.0}` to `test_nothing_above_the_band` (id `"eva"`).

- [ ] **Step 2: Run** the two test files. Expected: the new tests FAIL.

- [ ] **Step 3: Implement.**

- [ ] **Step 4: Run** `python -m pytest tests -q -m "not slow"`. Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add shaker tests
git commit -m "EVA thrusters: a rumble while the suit pushes"
```

---

### Task 12: One footstep per step, and handlers that never raise

**Files:**
- Modify: `shaker/character.py`, `shaker/settings.py` (footstep hint)
- Test: `tests/test_character_effects.py`, `tests/test_robustness.py`, `tests/test_baseline.py`

**Interfaces:**
- Consumes: everything above.

Rule: on `sc.actor.footstep.count`, skip when `sc.raw.e16.m39` is present and not 0 (the push-off). Otherwise trigger `"footstep"` at `max(0.15, sc.raw.e16.m40)`, or 1.0 if m40 is missing. New hint: "A light tap for each step, softer for gentle steps."

- [ ] **Step 1: Write the failing tests**

```python
def test_one_tap_per_step(rig):
    rig.send(footstep(down=True, strength=0.8)); rig.send(footstep(down=False, strength=0.9), dt=0.07)
    rig.send(footstep(down=True, strength=0.03), dt=0.2)
    assert [s for _, s in rig.engine.fired("footstep")] == pytest.approx([0.8, 0.15])

def test_footstep_without_fields_plays_full(rig):
    rig.send({"sc.actor.footstep.count": 1})
    assert [s for _, s in rig.engine.fired("footstep")] == [1.0]

def test_d_walk_footsteps(monkeypatch):
    downs = sum(1 for r in load_clip("d_walk") if r["eventKey"] == 16
                and {f["meaning"]: f["value"] for f in r["instances"][0]}.get(39) == 0)
    assert len(replay("d_walk", monkeypatch).engine.fired("footstep")) == downs
```

`tests/test_robustness.py`:

```python
@pytest.mark.parametrize("props", [
    {"sc.impact.count": 1}, {"sc.hit_taken.count": 1}, {"sc.raw.e3.m42": 0.5},
    {"sc.raw.e11.m38.x": 0.3}, {"sc.raw.e12.m39": 0}, {"sc.raw.e12.m39": 1},
    {"sc.raw.e12.m45": 2}, {"sc.actor.footstep.count": 1}, {"sc.raw.e16.m40": 0.5},
    {"sc.vehicle.accel.x": 1.0},
])
def test_partial_events_never_raise(rig, props):
    rig.send(props); rig.send(props)
```

- [ ] **Step 2: Run** `python -m pytest tests/test_character_effects.py tests/test_robustness.py -v`. Expected: the footstep tests FAIL. Any robustness failure is a bug in an earlier task: fix it there.

- [ ] **Step 3: Implement.**

- [ ] **Step 4: Remove `"footstep"` from `BASELINE_EFFECTS`**: `# 0.3.0: one tap per step, sized by the game`.

- [ ] **Step 5: Run** `python -m pytest tests -q -m "not slow"`. Expected: all pass.

- [ ] **Step 6: Commit**

```bash
git add shaker tests
git commit -m "Footsteps: one tap per step, softer for gentle steps"
```

---

### Task 13: Page, docs, notes and version 0.3.0

**Files:**
- Modify: `shaker/static/index.html:269`, `.github/README.md:25-37`, `docs/SHAKER.md` (lines ~194 and ~210 on defaults; "What is not known yet"), `shaker/telemetry.py` (notes docstring), `shaker/__init__.py`
- Create: `docs/releases/0.3.0.md`
- Test: `tests/test_docs.py`

**Interfaces:**
- Consumes: the final `EFFECTS` (labels and defaults).

- [ ] **Step 1: Write the failing test**

```python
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
```

- [ ] **Step 2: Run** `python -m pytest tests/test_docs.py -v`. Expected: FAIL.

- [ ] **Step 3: Write the changes.**
  - Page heading "On foot and EVA".
  - README "What you feel" table: add, in the ship column, explosions, hits taken, VTOL, turret turning, and "G-force and engine idle (off until you switch them on)"; in the on-foot column, landings and EVA thrusters.
  - `docs/SHAKER.md`: the defaults sentences also name G-force and Engine idle as off. In "What is not known yet", add a paragraph on the 2026-12-04/05 recordings, what they identified, and what is still unrecorded (ground vehicles, grenade throws, hits on foot; no real quantum jump since the spawn fix).
  - Notes at the top of `telemetry.py`: event 7 (hit: vector m38 strength, m42/m43 direction), event 8 m39 (intensity), event 11 (turret turn rate), e3 m42 (VTOL), e12 m39/m40/m45/m9/m42 (on ground, zero-g, EVA, velocity, suit thrust), e16 m38/m39/m40 (foot, down/push-off, strength), e12 m47 heart rate, and that the spawn freeze is all-zero.
  - `docs/releases/0.3.0.md` in the style of `0.2.1.md`: the use-at-your-own-risk line, install pointer (Update now, or the installer), "New" (the eight effects), "Fixed" (the three), "Good to know" (G-force and Engine idle start off; hit direction can't be felt on one shaker; ground vehicles wait for 5.0).
  - `__version__ = "0.3.0"`.

- [ ] **Step 4: Run** `python -m pytest tests -q -m "not slow"`. Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add shaker docs .github tests
git commit -m "Version 0.3.0"
```
