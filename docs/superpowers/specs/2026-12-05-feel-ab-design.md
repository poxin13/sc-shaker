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

Nine independent A/B switches, all starting on A:

Feel:
1. **Hit rumble**: a burst of hits becomes one building rumble instead of a stream of thuds.
2. **Bigger feels deeper**: hits taken, explosions and impacts are pitched by their strength.
3. **G-force drops the tone**: pulling G slides the whole rumble down towards the bottom of the band.
4. **Steady maneuvering**: a plain tone that follows the turn rate, without the 7 Hz flutter.
5. **Rough thrust**: while thrusting, the tone's pitch wanders slightly at random, like an engine.

Clarity (added for the muddiness concern):
6. **Incoming hits cut through**: while a hit taken, explosion or impact is sounding, your own gun kicks step back.
7. **Calmer sustained fire**: the first shots of a burst punch; a long burst settles to a lighter, evenly spaced patter.
8. **Fewer things at once**: when more continuous effects are playing than you allow (3 by default), the ones that
   matter most keep playing, judged by your order and by how strongly each is playing.
9. **Steady ducking**: hits push the hums down without pumping, and the hums come straight back;
   your own guns barely push them at all.

Also, outside the A/B box: **updates in one place** (the check, the result and the
Update now button together at the top of the page).

## Non-goals

No release and no push. No new D-BOX signals or new faders. No per-effect
frequency controls. No priority rules for the short thuds (switches 6 and 7
cover those).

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
  SimHub itself has no priority system (only routing to separate shakers, a
  per-effect minimum and a mute button); its users report effects fighting.
- The owner's 7.5-minute Hornet session (2026-12-05) replayed with the owner's
  settings: three or more ship hums played together 62% of the time, four
  (G-force, maneuvering, speed hum and thrust) 33%, five (with a hit rumble)
  0.2%. With a cap of 3, "order only" always silenced the speed hum (its level
  then: median 0.58). "Order times strength" with a weight of 0.75 per place
  also silenced mostly the speed hum (134 s), but let a strong speed hum beat a
  faint maneuvering or G-force (levels around 0.13–0.25) for about 19 s; at
  0.85 it silenced G-force for 61 s, too often; at 0.6 it behaved like order
  only. The fourth hum comes and goes about every two seconds in a dogfight,
  so a silenced hum must glide out and back, not switch; a 1.5x margin for
  hums already playing cut the back-and-forth by about 40%.
- The same session through the real engine showed what today's ducking does
  (the owner's ducking is 0.65). Hits taken alone pushed the hums down to
  about 54% two to four times a second: pulses. Firing the ship's own guns
  (128 s of the session) held every hum, G-force and maneuvering included,
  down to about 35%, swinging between about 35% and 73% within each second.
  In other words, shooting removes most of the flight feel, and a stream of
  hits pumps it. A missile launch pushed the hums to about 25% and they were
  still at half 0.5 s later. The limiter (which turns the whole mix down
  above 0.95) never engaged in the session at the owner's levels, so it is
  not a source of the mud.

## Approaches

1. **One switch per idea, on the control page, live (chosen).** Tells the owner
   which change helps; flips mid-flight or mid-replay.
2. One switch for all nine: simpler, but a mixed result can't be untangled.
3. Two separate builds: can't be compared within the same moment of flight.

## Design

### Switches

A settings entry `feel_b`: nine booleans, all false, saved in shaker.json
and merged like every other setting (unknown keys ignored, missing keys
default). The control page gets a box "Try new feel (A/B)" with nine rows:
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
   A top-up of a growing explosion or impact is pitched by the new total, not
   by the difference it adds.
3. **G-force drops the tone** (engine): G-force's pull on the shared tone's
   pitch counts three times as strongly, and its target falls with G:
   `32 Hz - 12 Hz x level` (written around the 40 Hz nominal centre, so the
   band clamp holds it at the bottom of the owner's band at high G).
4. **Steady maneuvering** (engine): the maneuvering part plays without its
   7 Hz swell.
5. **Rough thrust** (engine): the shared tone's pitch gets a random offset that
   moves to a new random target every 1/8 s and glides there, with depth
   `±2 Hz x thrust level`, counted only while thrust is heard (nothing while
   it is switched off or stepped aside by switch 8); the band clamp still
   applies. It is one oscillator, so it cannot beat.
6. **Incoming hits cut through** (engine): while a `hit_taken`, `explosion` or
   `impact` voice is sounding, and for 0.15 s after its trigger, new
   `shipgun` and `weapon` kicks play at 30% strength. A hit rumble (switch 1)
   that can be heard counts too, since only its first hit thuds.
7. **Calmer sustained fire** (telemetry): kick strength is full for the first
   0.3 s of a burst, then eases to 40% over the next second, and recovers after
   0.5 s without a shot; kicks are at least 0.08 s apart (at most about 12 a
   second, few enough to stay separate pulses). Applies to ship guns and
   hand-held weapons.
8. **Fewer things at once** (engine): the hums compete only when more of them
   are above 0.1 than the cap allows (a setting, 1 to 6, default 3). Each
   competing hum scores `level x 0.75^place`, where `place` is its position
   among that section's hums in the owner's order (0 = most important), and a
   hum already playing scores 1.5x (so places don't flip back and forth). The
   top scores keep playing; the others glide out over about 0.4 s and glide
   back the same way when there is room. The hit rumble counts as a hum, at
   the Hits taken row's place. `level` is how hard the game drives the
   effect, not the fader, so turning a fader down doesn't change priority;
   a hum that is switched off (for the rumble: Hits taken) takes no place.

9. **Steady ducking** (engine + one telemetry rule): how far a thud pushes
   the hums depends on what it is:
   - by the full Ducking setting: things that hit you: Explosions, Impacts,
     Hits taken, Landings;
   - by 30% of it: everything you do or your ship does: Ship guns, Hand-held
     weapons, Missile launch, Landing gear, Power, Ship events, the VTOL
     clunk, the quantum wind-up and drop-out, jump point buffets, Footsteps,
     Heartbeat.
   The push follows each thud's loudness while it rings (a long boom keeps
   the dip as long as it is felt, a gun kick only briefly), holds for 0.15 s
   past the latest thud (0.45 s inside a burst, when another thud came within
   the previous 0.6 s, so hits two to four a second still give one steady dip),
   then releases over 0.15 s. A burst gives one steady
   dip instead of a dip per thud, and the hums are back about 0.3 s after
   the last thud stops ringing. And when a crash ends the flight (the ship's
   data stops right after a collision), the ship hums stop with the impact
   instead of fading out 0.35 s later. (Today: every thud pushes by the full
   amount and releases over 0.18 s at once, which pumps; the jump point
   buffets even pump the tunnel hum itself every 0.6 s.)

### How thuds and hums hand over

Thuds never take a hum's place: the cap in switch 8 counts hums only, so a
missile hit during a hard turn does not silence G-force. The only way a thud
moves a hum is ducking, which switch 9 makes steady and quick to recover.
When a hum does lose its place to another hum, it glides out and back over
about 0.4 s, never steps.

### Scenarios, walked through

What the owner should feel with the switches on B (and today, on A):

| Scenario | Today (A) | With B |
|---|---|---|
| Firing guns in a hard turn | hums held at about 35% and swinging; up to 30 kicks a second | hums stay at about 80%; kicks punch, then settle to a light even patter, at most about 12 a second |
| Firing a missile | hums pushed to about 25%, half back after 0.5 s | hums stay at about 80% under the clunk and the motor |
| A burst of hits during high G | hums pump 2-4 times a second down to about 54% | first hit thuds, the rest build a rumble; one steady dip, back about 0.3 s after the last hit; your own guns step back meanwhile; G-force keeps its place |
| A missile hit while boosting or at high G | a deep dip while the boom rings | the same, deeper boom for a strong hit, no pumping, G-force keeps its place |
| A crash at speed you survive | impact thump, hums dip and return | the same, bigger crashes deeper; G-force ignores the crash frame |
| A crash that destroys the ship | thump, hums fade about 0.35 s after the data stops, booms from your own ship | hums stop with the thump; booms as before (an explosion within 0.15 s of the crash joins the thump) |
| Dogfight: guns, hits and turning together | everything pumps | the above together, at most 3 hums, the important ones kept |
| Jump point tunnel | buffets pump the tunnel hum | buffets push lightly |
| Landing, gear, power, VTOL, seat | each clunk dips the hums fully | each dips them lightly |
| On foot: full-auto weapon, jumps | a kick per round; landing thump | full-auto settles like ship guns; landing thump unchanged |

### Priority order

The order is the order of the rows in each section of the control page (In a
ship; On foot and EVA; a Ground vehicle section later), so each scenario has
its own. Rows are reordered by dragging, or with ▲▼ buttons for a tablet, and
the order is saved in shaker.json per section. Only the hums' relative order
matters; thuds stay where the owner puts them. The new default order of the
ship section puts the informative hums first: Hits taken (its rumble),
G-force, Maneuvering, Thrust, VTOL, Turret turning, Quantum travel, Wormhole,
Speed hum, Engine idle; the thuds keep today's order around them. On foot the
only hum is EVA thrusters, so the cap never bites there today.

### Updates in one place

Today **Check now** is in the App section at the bottom while **Update now**
appears in the setup box at the top. Both move into one line at the top: the
version, **Check now**, the result, and **Update now** when there is one. The
daily-check switch stays in the App section.

### Testing

- Every existing test passes with all switches on A, including the clip
  baseline.
- Per B: a behaviour test, and for the engine ones the existing kinds of check
  (nothing above the band, no click when the switch flips mid-effect, steady
  where it should be steady).
- Clips used: `b_hits` (rumble, cut-through), `g_burst` (calm fire), `a_turn`
  (G-force, fewer things at once).
- Priority: a test that a saved order changes which hum is silenced, that a
  strong low hum beats a faint high one, that the 1.5x margin holds a place,
  and that a silenced hum glides rather than steps.
- Ducking: a burst of thuds 0.1 s apart gives one steady dip (no swing above
  a small ripple), gun kicks dip the hums by at most 30% of the setting, the
  hums are back within 0.35 s of the last thud, a long boom holds the dip
  while it rings, and a crash that ends the ship's data stops the ship hums.
- Headroom: the busiest clips (g_burst, b_hits) at the default levels never
  engage the limiter with all switches on B.

### Trying it

The test build installs into the owner's normal SC Shaker with the installer's
`-Source` option and starts from the usual shortcut. Its version is `0.3.0.1`
(the installer accepts it; the update check reads four-part versions, so it
counts as newer than 0.3.0 and older than 0.3.1, and nothing is offered while
0.3.0 is the latest release). Going back is a normal reinstall of 0.3.0. The best
desk test is the control page's **Replay** of the 7.5-minute Hornet session,
flipping switches around 3:20, the busiest stretch.

## Left to the builder

Exact smoothing and glide constants within the values above; how the rumble
level is wired to the Hits taken fader; the page layout of the box and of the
update line; the drag interaction details; how the switches and the order
are exposed to the engine and the telemetry.

## Later ideas (parked by the owner)

1. **Effect groups (Maneuvering / Combat / Ship systems).** The owner's session
   showed that "keep the strongest one per group" would flip combat on and off
   13-26 times a minute and cut flight to one hum for 139-212 s of a 454 s
   session. A softer variant to try if mud remains: while combat thuds are
   ringing, the hum cap drops by one. Grouped rows could also be a page layout.
2. **Testing effects together.** Short scenes cut from the owner's recordings
   (a hard turn, the 3:20 dogfight, a missile hit, a burst of incoming fire)
   added to the Recordings list for Replay. Alternatives: a Scenes panel on the
   page, or ticking several effects to test together.
