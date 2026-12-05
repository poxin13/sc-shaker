# Feel A/B switches: design

Date: 2026-12-05. Branch `feel-ab`, local only (not pushed, not released).

## Intent

After the first 0.3.0 session the owner's concern is clarity: when the ship is
turning, being hit and firing all at once, everything turns to mud. Other
shaker drivers (IL2Shaker, SimHub, SimShaker) suggested several ideas. Rather
than guess, each idea becomes a switch between today's behaviour (A) and the
new one (B), flipped live, so the owner can judge them in real flight and in
replays of real sessions at the desk.

## Goals

Eight independent A/B switches, all starting on A:

Feel:
1. **Hit rumble**: a burst of hits becomes one building rumble instead of a stream of thuds.
2. **Bigger feels deeper**: hits taken, explosions and impacts are pitched by their strength.
3. **G-force drops the tone**: pulling G slides the whole rumble down towards the bottom of the band.
4. **Steady maneuvering**: a plain tone that follows the turn rate, without the 7 Hz flutter.
5. **Rough thrust**: while thrusting, the tone's pitch wanders slightly at random, like an engine.

Clarity (added for the muddiness concern):
6. **Incoming hits cut through**: while a hit taken, explosion or impact is sounding, your own gun kicks step back.
7. **Calmer sustained fire**: the first shots of a burst punch; a long burst settles to a lighter, evenly spaced patter.
8. **Fewer things at once**: when more than two continuous effects are playing, only the two strongest keep playing.

## Non-goals

No release and no push. No new D-BOX signals or new faders. No per-effect
frequency controls.

## Anti-goals

- **A must stay exactly 0.3.0.** With every switch on A, every clip replays as
  it does today (the baseline and all current tests unchanged).
- **No beating.** Every continuous sound stays on the one shared tone.
- **Nothing outside the band, no clicks** when a switch flips mid-effect.
- **No new mud.** A B that turns out busier than its A is a valid answer to the
  test, but none may add a sound on top of the mix without taking one away
  (for example the hit rumble replaces the thuds it absorbs).

## Research notes (for the record)

- Below about 60 Hz the skin perceives vibration as "flutter" and above it as
  a hum (the classic Meissner/Pacinian split, now known to be approximate). So
  a plain 30 Hz sine already feels flutter-like; the shaker adds no flutter of
  its own. What the seat adds is resonance: some frequencies come through
  stronger (the owner's sweep found the strongest) and hits can ring a little.
- Other drivers keep sustained loads steady (IL2Shaker: G-force a plain 25 Hz
  sine, roll rate a plain 30 Hz sine) and use pulsing for cyclic events (SimHub
  users build roughly 12 Hz pulses for ABS). SC Shaker's 7 Hz maneuvering
  flutter is closer to the ABS idea; switch 4 tests the steady alternative.
- SimHub's own advice: no more than about three continuous effects per shaker.
  Switch 8 tests two.

## Approaches

1. **One switch per idea, on the control page, live (chosen).** Tells the owner
   which change helps; flips mid-flight or mid-replay.
2. One switch for all eight: simpler, but a mixed result can't be untangled.
3. Two separate builds: can't be compared within the same moment of flight.

## Design

### Switches

A settings entry `feel_b`: eight booleans, all false, saved in shaker.json
and merged like every other setting (unknown keys ignored, missing keys
default). The control page gets a box "Try new feel (A/B)" with eight rows:
the name, an A | B control, and one line saying what B does. Changes apply on
the next audio block or event, like the faders.

### Each B

1. **Hit rumble** (telemetry + engine): a hit taken adds `0.25 s x strength`
   to a rumble timer, capped at 1.5 s. If no rumble was running, the hit also
   plays its normal thud; hits that land while the rumble runs add time only.
   The rumble is a level on the shared tone under the Hits taken fader, at
   loudness `remaining / 1.5`, so a burst builds and then fades.
2. **Bigger feels deeper** (engine): for `hit_taken`, `explosion` and `impact`
   voices, every pitch is multiplied by `1.15 - 0.30 x strength` before the
   band clamp (weakest about 15% higher than today, strongest about 15% lower).
3. **G-force drops the tone** (engine): G-force's pull on the shared tone's
   pitch counts three times as strongly, and its target falls with G:
   `32 Hz - 12 Hz x level` (written around the 40 Hz nominal centre, so the
   band clamp holds it at the bottom of the owner's band at high G).
4. **Steady maneuvering** (engine): the maneuvering part plays without its
   7 Hz swell.
5. **Rough thrust** (engine): the shared tone's pitch gets a random offset that
   moves to a new random target every 1/8 s and glides there, with depth
   `±2 Hz x thrust level`; the band clamp still applies. It is one oscillator,
   so it cannot beat.
6. **Incoming hits cut through** (engine): while a `hit_taken`, `explosion` or
   `impact` voice is sounding, and for 0.15 s after its trigger, new
   `shipgun` and `weapon` kicks play at 30% strength.
7. **Calmer sustained fire** (telemetry): kick strength is full for the first
   0.3 s of a burst, then eases to 40% over the next second, and recovers after
   0.5 s without a shot; kicks are at least 0.08 s apart (at most about 12 a
   second, few enough to stay separate pulses). Applies to ship guns and
   hand-held weapons.
8. **Fewer things at once** (engine): when more than two continuous effects
   are above 0.1, only the two with the highest current loudness keep playing;
   the others glide down with the normal level smoothing and come back when
   there is room.

### Testing

- Every existing test passes with all switches on A, including the clip
  baseline.
- Per B: a behaviour test, and for the engine ones the existing kinds of check
  (nothing above the band, no click when the switch flips mid-effect, steady
  where it should be steady).
- Clips used: `b_hits` (rumble, cut-through), `g_burst` (calm fire), `a_turn`
  (G-force, fewer things at once).

### Trying it

The test build installs into the owner's normal SC Shaker with the installer's
`-Source` option and starts from the usual shortcut. Its version is `0.3.0.1`
(the installer accepts it; the update check treats it as unknown, so it offers
nothing while testing). Going back is a normal reinstall of 0.3.0. The best
desk test is the control page's **Replay** of the 7.5-minute Hornet session,
flipping switches around 3:20, the busiest stretch.

## Left to the builder

Exact smoothing and glide constants within the values above; how the rumble
level is wired to the Hits taken fader; the page layout of the box; how the
switches are exposed to the engine and the telemetry.
