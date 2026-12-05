# D-BOX effects for 0.3.0: design

Date: 2026-12-05. Project: SC Shaker (fork of m1ndgames/sc-api), public at
github.com/poxin13/sc-shaker. Current release: 0.2.1.

## Intent

D-BOX's own Star Citizen profile lists effects that SC Shaker does not play.
The owner flew identification sessions (mostly Arena Commander) to find which
D-BOX values carry each one, and wants SC Shaker to cover what a D-BOX seat
gets. Everything still comes from D-BOX data only: never the game log, never
the telemetry service.

The recordings also caught three things going wrong today. They ship with the
new effects as one release, 0.3.0, tested by the owner in one session.

## Goals

New effects:

1. **Explosions**: a heavy boom with a longer tail when a missile or ship
   blows up near you.
2. **Hits taken**: a thud each time your ship is shot.
3. **VTOL**: a motor whir while the engines rotate, a soft clunk when they
   settle.
4. **Turret turning**: a motor hum that follows how fast you turn a turret.
5. **G-force**: a pressure rumble from sustained acceleration in hard turns
   and burns.
6. **Engine idle**: a low hum while the ship is powered.
7. **Landings**: a thump when you land on foot, sized by how fast you fell;
   full strength for a fall that costs health.
8. **EVA thrusters**: a soft rumble while the suit thrusts, stronger when it
   brakes.

Fixes:

9. **Quantum hum at an Arena Commander spawn** stops.
10. **Missile hits** play at the strength the game reports (it reported full
    strength; the app played them at its 30% floor).
11. **Footsteps** play one tap per step, not two, and gentle steps and jumps
    stay soft.

And: the telemetry code gets tests, which it has none of today.

## Non-goals

- **Ground vehicles** (acceleration, suspension): not recorded. CIG is
  reworking them in 5.0; they come with the next game patch.
- **Grenade throws and hits on foot**: not recorded yet; a later recording.
- **Direction of hits.** The game sends where a hit came from, but one
  shaker cannot express it. Hits taken is one thud sized by strength.
- **Changes to upstream files** (`scapi/`). New event names are added at
  import time, as `shaker/telemetry.py` already does for events 5 and 6.
- **New engine machinery.** Every new effect is one of the two kinds the
  engine already renders: a one-shot thump ("hit") or a continuous tone on
  the shared carrier ("level"), as quantum travel and the wormhole already
  combine both under one fader.

## Anti-goals

- An effect that plays when nothing happened (what the spawn hum does today).
- New constant hums drowning the hits that matter. The two that run all the
  time (G-force, Engine idle) start switched off.
- Any change in how the existing, hand-tuned effects feel, other than the
  three fixes.

## Constraints

- One mono bass shaker; every effect stays inside the user's band
  (`band_low`..`band_high`, defaults 22–70 Hz) around `centre`, like the rest.
- Python 3.13, the existing dependencies, tests that run on the release
  workflow (`pytest tests -q -m "not slow"` on windows-latest).
- A user's existing `shaker.json` keeps every setting; new effects appear with
  their defaults.

## Approaches

1. **Split and test (chosen by the owner).** Split the sink into a ship part
   and a character part behind the same `TelemetrySink` entry point, add the
   new effects to the right part, and pin each with tests: hand-built events
   for edge cases, plus short clips cut from the owner's recordings, replayed
   to check what fires. More work up front; ground vehicles later get an
   obvious place, and regressions like the spawn hum are caught before release.
2. **Grow in place.** Another block per effect in `TelemetrySink.update`, as
   so far. Fastest, but the function roughly doubles with still no tests, and
   only the owner's play-testing checks it.
3. **Rules table** (each effect as event/field/threshold data). Dropped:
   too rigid for effects that remember what just happened (the spawn check,
   collisions, landings).

## Design

### Structure

`shaker/telemetry.py` keeps `TelemetrySink` with the same `update(props)`,
`status()`, `forward`, `vehicle`, `in_vehicle_until` and `heart_rate`, so
`app.py`, the gRPC service and the UI see no change. Inside, it hands each
event's properties to:

- a **ship** part: everything that reads the vehicle frame or a vehicle
  event: thrust, speed hum, maneuvering, quantum, wormhole, collisions,
  power, gear, decoupling, seat changes, ship guns, missiles, and the new
  Explosions, Hits taken, VTOL, Turret turning, G-force, Engine idle;
- a **character** part: footsteps, heartbeat, hand-held weapons, and the new
  Landings and EVA thrusters.

The shared "seated" state (ship frames arriving) decides ship guns versus
hand-held weapons, as today. File and class names are the builder's call.

**Order of work:** first record what today's sink plays for every clip (the
triggers and level traces), then split, and require the split to produce
exactly that. Only then add the fixes and the new effects. The recorded
baseline is the regression net for the three anti-goals.

### Where each signal comes from

Property names are as `scapi.mapping.map_event` produces them: mapped names,
or `sc.raw.e<event>.m<field>` with `.x/.y/.z` for vectors.

| Effect | D-BOX source | Rule | Strength |
|---|---|---|---|
| Explosions | event 8 (`sc.impact.count`), intensity `sc.impact.a` (field 39, 0.4–1.0 seen) | Event 8 arrives in clusters of 2–3 within 0.2 s (recording B: 60.43, 60.52, 60.61 s). One boom per cluster: a new boom only after 0.5 s; a stronger event inside the first 0.25 s tops the boom up, as collisions already do. | `max(0.3, intensity)`; if intensity is missing, the vector size against `reference.impact` as today |
| Hits taken | event 7: any `sc.raw.e7.*` property; strength = size of vector field 38 (2–19 seen) | One thud per event, at most one per 0.07 s (bursts reach 10 hits a second). | `max(0.25, size / reference.hit_taken)`, `reference.hit_taken` = 15 |
| VTOL | `sc.raw.e3.m42`: 0 off, 1 on, travels smoothly over 3.2 s each way | Level 1.0 while the value is strictly between 0.01 and 0.99 and changing; a clunk when it arrives at 0 or 1 after travelling. Capped at 12 s of travel, like the gear. Reset on a seat change. | whir level 1.0, clunk 1.0 |
| Turret turning | event 11, vector `sc.raw.e11.m38` = turn rate in rad/s (0.45 slow, 1.4 fast, 0.002 at rest); sent every frame only while in a turret | Level follows the rate; it fades by itself when the events stop (the engine's stale timeout). | `unit(rate, reference.turret_rate = 1.4, dead 0.05)` |
| G-force | `sc.vehicle.angular_velocity` = the ship's actual acceleration, m/s² (about 206 in a hard turn) | Smoothed over about 0.3 s, ignoring frames that belong to a collision spike and anything during quantum travel. | `unit(accel, reference.gforce = 200, dead 30)` |
| Engine idle | `sc.raw.e3.m4` (power, 1 = on) while ship frames arrive | Steady level while powered and not in quantum travel; whether it eases off as thrust and speed take over is the builder's call. | 1.0 |
| Landings | event 12: `sc.raw.e12.m39` (1 off the ground, 0 grounded) and the character velocity `sc.raw.e12.m9.z` | On m39 going 1 → 0, the landing speed is the downward vertical velocity on that landing frame (the last airborne frame reads about 0.13 m/s less; the speeds quoted here are landing-frame values). Below 1.5 m/s nothing plays (walking over bumps makes 0.05 s "airborne" blips at 0.9 m/s or less). Not while seated. | `0.25 + 0.75 · unit(speed, reference.landing = 12, dead 1.5)`: a jump (3.3 m/s) ≈ 0.36, the ledge drop (7.5) ≈ 0.68, the 8.5 m/s jump out of a ship ≈ 0.74, the 11.8 m/s fall that cost 4 health ≈ 1.0 |
| EVA thrusters | event 12: vector `sc.raw.e12.m42` (3.5 thrusting, 8–17 braking), only while `sc.raw.e12.m45` = 2 (EVA) | Level follows the push. | `unit(push, reference.eva_thrust = 12, dead 0.5)` with a gentle curve so plain thrusting is clearly felt |

The game sends nothing for fall damage itself (no hit event, no shake, no new
field), so Landings' full strength at about 12 m/s is what makes a damaging
fall hit hardest.

Whether a landing in zero-g (event 12 field 40 = 1) should use the full speed
instead of the vertical part is for the builder to check against recording C;
in recording J gravity was back before touchdown.

### The fixes

- **Spawn hum.** A frozen ship frame whose vectors are all exactly zero is
  not quantum travel. At an Arena Commander spawn every vector is exactly
  zero from the very first frame: recordings hum (418 frozen frames), A
  (4,233), B and missile (637). In a real jump only the velocity is zero;
  the rest of the frame (thrust demand, orientation) freezes at its last
  values. (Designer's call, over "the frame must have changed since the seat
  began": that rule would silence the hum for anyone who takes a seat
  mid-jump, and could let a quick Arena Commander respawn that never pauses
  the frames for `SEAT_GAP` hum again.) No real quantum jump is on disk any
  more (the earlier recordings went with the old folder), so the real-jump
  cases (frozen after flying; frozen from the first frame after sitting down
  mid-jump) are hand-built tests, and the owner's next jump in the PU checks
  the real thing.
- **Missile hits.** Event 8 moves from Impacts to the new Explosions effect,
  sized by its intensity (above). Impacts keeps collisions, detected from the
  acceleration spike as today.
- **Crashes that also send event 8.** Upstream's notes say event 8 came
  with a crash in its capture; none of the owner's recordings has a
  collision. An event 8 that arrives while a collision spike is under way,
  or within 0.15 s after one was played, belongs to that collision: it tops
  up the Impacts thump (the existing "still building" rule) instead of
  playing an Explosion. (Designer's call, so a crash keeps feeling as it does
  today.) The ship part therefore keeps the collision and explosion state
  together.
- **Footsteps.** Play only on the foot-down event (`sc.raw.e16.m39` = 0;
  the push-off follows 0.07 s later with 1), at `max(0.15, sc.raw.e16.m40)`
  (0.5–1.0 walking and sprinting, 0.03–0.11 for a standing jump). It stays
  off by default.

### Effects table, defaults and sound

New entries in `shaker/settings.py` `EFFECTS`, in this UI order within their
group:

| Effect | Kind | Group | Default | Starting gain |
|---|---|---|---|---|
| Explosions | hit | ship | on | about 0.70 |
| Hits taken | hit | ship | on | about 0.40 |
| VTOL | level (with a clunk) | ship | on | about 0.30 |
| Turret turning | level | ship | on | about 0.30 |
| G-force | level | ship | off | about 0.25 |
| Engine idle | level | ship | off | about 0.12 |
| Landings | hit | foot | on | about 0.50 |
| EVA thrusters | level | foot | on | about 0.30 |

Each gets a one-line hint in the style of the existing ones. New `reference`
values: `hit_taken` 15, `turret_rate` 1.4, `gforce` 200, `landing` 12,
`eva_thrust` 12.

Sound, as starting points the owner tunes by feel (pitches written around the
engine's nominal 40 Hz centre and scaled into the user's band like the rest):

- Explosions: a deeper, longer boom than Impacts, with a rumble tail of
  about half a second.
- Hits taken: short and dull, lower than the gun kick so the two are told
  apart.
- VTOL: a whir on the shared carrier, with a gear-like clunk at the end.
- Turret turning: a motor tone whose pitch rises a little with speed.
- G-force: low and heavy. Engine idle: low and soft.
- Landings: a single heavy thump, longer than a footstep.
- EVA thrusters: soft, mid-band.

New level effects join the shared carrier like the existing five (a pitch
entry each), so the no-beating and no-click guarantees of the existing level
tests must still hold with them playing.

### Control page

The new faders appear from the effects table, with test buttons, as the
existing ones do. The "On foot" heading becomes "On foot and EVA".

### Event names

`EVENT_NAMES` gains 7 (hit taken) and 11 (turret) at import time, next to 5
and 6. Mapping fields to names is optional; raw names are fine.

### Tests

1. **Hand-built events** per effect, including the edge cases: a 0.9 m/s
   bump stays silent; a 12 m/s landing plays at full strength; a landing while
   seated plays nothing; a three-event explosion cluster plays one boom; a
   burst of hits faster than 0.07 s is thinned; VTOL parked half way stops
   whirring after 12 s; the turret level falls to zero when its events stop;
   an all-zero freeze plays no quantum, while a freeze after flying does, and
   so does a non-zero freeze from the first frame after a seat change; an
   event 8 inside a collision spike, or 0.1 s after one, tops up Impacts and
   plays no Explosion; the push-off footstep plays nothing.
2. **Recording clips**, replayed through `TelemetrySink` with a controlled
   clock, asserting what fires:
   - hum, A, missile (first seconds): no quantum;
   - missile (around 19.6 s) and B (around 60.4, 66.5, 93.5 s): one
     explosion per cluster, at the game's intensity;
   - B (around 70.5–72.5 s): hits taken during the burst;
   - C: EVA thrusters only while thrusting;
   - D: landings at 3.3 and 7.5 m/s with the strengths above, bumps silent,
     one footstep per footfall;
   - J: the 8.5 and 11.8 m/s landings;
   - F: VTOL whir during travel and a clunk at each end, nothing else;
   - G: turret level following the rate, 19 ship gun kicks.

   Clips are a few seconds each, cut from the owner's recordings in
   `%LOCALAPPDATA%\SC Shaker\data\captures`. The labels used here are:

   | Label | File | What it holds |
   |---|---|---|
   | A | session-20261204-234110 | ship basics, spawn freeze |
   | B | session-20261204-234608 | hits and explosions |
   | hum | session-20261204-234922 | short spawn hum |
   | missile | session-20261204-235314 | missile hit re-test |
   | C | session-20261204-235608 | seat, ladder, door, EVA thrusters |
   | D | session-20261204-235927 | walk, sprint, jumps, ledge drop |
   | F | session-20261205-000049 | VTOL on/off twice |
   | G | session-20261205-000153 | turret seat, turning, one burst |
   | J | session-20261205-000648 | high jumps, EVA landing with damage |

   They
   keep only `post_event` records, with times rebased to start at zero (the
   connection records hold the game's keys and the peer address and must not
   go in). Stored gzipped under `tests/data/`, about 1 MB in all, and read
   through before committing to confirm they hold only numbers and ship
   names.
3. **The baseline** (above): every clip's triggers and level traces from
   today's sink, compared after the split.

### Release

Version 0.3.0: `shaker/__init__.py`, `docs/releases/0.3.0.md`, the README's
effects list and `docs/SHAKER.md` updated. Published by the tag workflow;
ask the owner before pushing the tag.

The owner's play-test, in one Arena Commander session: spawn (no hum), fire
and take missile hits, get shot, bump into something (a crash should feel as
it does today), VTOL on/off, sit in a turret and turn, switch G-force and
Engine idle on to judge them, jump, drop from a height, EVA thrust.

## Left to the builder

Recipes, gains and smoothing constants within the starting points above;
file and class names for the split; how the clips are cut and replayed; the
zero-g landing question; whether Engine idle eases off under thrust.
