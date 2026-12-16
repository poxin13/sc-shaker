# SC Shaker

Drives one bass shaker from Star Citizen's haptic telemetry. No SimHub.

```
Star Citizen --(D-BOX LiveMotion, gRPC/TLS)--> scapi --> shaker --> sound card --> amp --> shaker
```

`scapi` is the upstream sc-api server, unchanged. `shaker/` is a consumer that
receives the mapped telemetry in-process and synthesises low-frequency audio.

**Use this at your own risk.** It is not known whether Cloud Imperium Games
allows the game's D-BOX integration to be used this way, and until there is an
answer it should be treated as something that could put an account at risk.
The warning at the top of the [README](../.github/README.md) says more.

## Install and run

Install with `Install-SC-Shaker.bat` from the latest release (steps, the
Windows warning about the file and the PowerShell alternative are in the
[README](../.github/README.md#install)). It installs to
`%LOCALAPPDATA%\SC Shaker` and adds **SC Shaker** to the Desktop and Start Menu.
Double-click that to start it; the first start opens the control page. If you
run from a git clone instead, use `run-shaker.bat` (the Desktop shortcut comes
from `make-shortcut.bat`); the first start of a clone installs Python packages
under `%USERPROFILE%\.sc-shaker`, which takes about a minute.

The icon in the notification area is the sign that it is running:

| Icon | |
|---|---|
| grey | running, waiting for Star Citizen |
| amber | Star Citizen is connected |
| red | muted |

Double-click the icon for the control page at <http://127.0.0.1:8765/>.
Right-click it for Mute, Report a bug and Quit. Opening the shortcut while the app is already
running opens the control page instead of starting a second copy.

**Start the app before the game, to be safe.** The game connects each time it
sets up D-BOX (its `Game.log` shows "DBOX successfully initialized"), not only at
launch. A game that was already running connects the next time it sets up
D-BOX, usually when you load into the universe; restarting the game is the sure
way. Quitting and restarting the app mid-game is not safe: the game did not come
back within three minutes when this was tried, so leave the app running while
you play.

To pick up a change without losing the game, right-click the tray icon and
choose **Reload settings file**. That loads `shaker.json` and the effect code
(`settings.py`, `engine.py`, `signals.py`, `ship.py`, `character.py`,
`telemetry.py`, `audio.py`) again while the game stays connected, and an open
control page refreshes itself. If the new code has a mistake in it, the reload
is refused and the old code keeps running. Changes
to `app.py`, `web.py`, `tray.py` or `__main__.py` still need a full restart.
`POST /api/reload` does the same from a script.

To start it with Windows, use the **Start with Windows** switch in the
App block on the App tab of the control page. (From a git clone, run
`make-shortcut.bat startup` instead; to undo that, delete "SC Shaker" from the
folder that `shell:startup` opens.)

If a git clone's folder is moved, run `make-shortcut.bat` again.

D-BOX's own programs (HaptiSync Center, Motion Engine) do not need to be
running. This app answers the game in their place.

### Setup checks

The bar at the top of every tab has a setup chip: green "Setup looks good",
amber with a warning (for example "Star Citizen is not connected"), or red "1
setup problem" when something needs doing. When a check fails, a red banner
under the bar lists each problem with a button, on every tab. Clicking the chip
opens the App tab, where **Setup checks** lists every check with its state.
The fixes:

- **Download D-BOX HaptiSync Center 1.4.0**, if the connector is missing. The
  link is
  <https://www.d-box.com/hubfs/Software-Downloads/HSC_Releases/HSC_1.4.0_setup.exe>.
  1.4.0 is the version this was tested with; newer ones are untested.
- **Set up connector** points D-BOX's connector at this app and its
  certificate (the app makes the certificate itself on its first start).
  Windows asks for permission (administrator) once.
- **Choose a sound card**.

**Report a bug** (in the top bar, and on the App tab) puts a short description
of your setup on the clipboard and links to the issue form, to paste the
details into a bug report. The tray icon has the same thing, **Report a bug
(copies your setup details)**.

Installing or updating D-BOX's own Star Citizen haptic code in HaptiSync Center
resets the connector: it re-creates D-BOX's Star Citizen folder and removes SC
Shaker's settings there. Afterwards press **Set up connector** again. It can
also remove the D-BOX library from that folder, possibly only at the next
Windows restart; the game then never connects, and the setup checks say "The
game's copy of D-BOX's connector is missing" (SC Shaker 0.4.0 and later notice this). The same button puts it back.

What the connector setup changes, for the curious (this follows upstream's
`docs/MANUAL.md`). It needs D-BOX HaptiSync Center to be installed, since
that is where D-BOX's `dbxLive64.dll` comes from; the file is not in this
repository. It changes two folders under `C:\ProgramData\D-BOX\Gaming\LiveMotion\`,
and nothing in the game's own folder:

- `StarCitizen\` is created if it is missing, and the D-BOX library the game
  loads is copied into it from `LiveMotionConnector\` if it is not there.
- In both folders, `LiveMotionConnector.config` and `livemotion.crt` are
  written, so the library dials this app (port 51666) instead of D-BOX's
  Motion Engine (port 61666). Originals are kept beside them as
  `*.sc-api-backup`. Uninstalling puts those back and removes SC Shaker's two
  files wherever there was no original; D-BOX's own files stay.

`--provision` alone is not enough: the library reads its address and
certificate from `LiveMotionConnector\`, not from `StarCitizen\`.

From a git clone, the same can be done by hand from an administrator prompt:

```bash
sh scripts/make_cert.sh
python tools/patch_connector.py --apply --app-key StarCitizen --port 51666
```

To put D-BOX back as it was: uninstall (below), or from an administrator prompt
in a clone:

```bash
python tools/patch_connector.py --restore
```

### Updates

The bar at the top of the page shows the version and **Check for updates**,
which checks on demand. When a new version is on GitHub it reads "Version X is
ready" with **Update now** and **What's new** (the release notes). The app
checks once a day; **Check for updates every day** on the App tab switches that
off. The update check and the
installer talk only to GitHub, the official Python package on NuGet and PyPI.
There is no telemetry.

### Save and load settings

**Save to a file** on the App tab saves your sliders and choices as a file;
**Load from a file** loads one, for moving to another machine or keeping a
known-good setup.

### Uninstall

Use **Uninstall SC Shaker** in the Start Menu, or Apps & features. It asks
whether to keep your settings and recordings. If it changed D-BOX's connector
settings, it asks Windows for permission to put them back.

### Where your files are

Everything the app keeps is in `%LOCALAPPDATA%\SC Shaker\data`: `shaker.json`
(settings), `certs\`, `captures\` (recordings) and `shaker.log`. A git clone
uses the same folder and moves its old files there on its first start (from
another drive, it copies them, then deletes the originals); `shaker.log` says
what was moved.

## First power-up

1. Turn the amplifier's volume right down. The app starts muted.
2. On the Shaker setup tab, choose the sound card the amplifier is plugged into.
3. Unmute, then press **Test** on Collisions (Effects tab), the strongest effect.
4. Raise the amplifier volume until that thump is as strong as you ever want
   it, with no knocking or rattling. Leave the amplifier there.

From then on the amplifier knob is the ceiling and the page's sliders work below
it. The app's limiter holds its output to 95 % of full scale and turns the level
down rather than clipping, so the calibrated maximum cannot be exceeded. The page shows "Limiting" only
when the limiter turns things down by more than about 1 dB; the half-decibel
touches of a full-strength collision are not reported.

## What protects the shaker

- **Frequency.** Every effect is built from tones inside the band set by
  "Lowest frequency" and "Highest frequency" (22 to 70 Hz by default). Nothing
  outside it is generated, so there is nothing to filter out.
- **Level.** The limiter, plus the amplifier volume you set above.
- **Heat.** Continuous effects (thrust, speed, turning) default to modest
  levels, and they fade out within half a second if telemetry stops.

## Finding your shaker's range

On the Shaker setup tab, under **Tune to your seat**, **Play tone** plays one
steady tone, in place of the effects, at the frequency of the slider under the
strip. Move it with the
mouse, the arrow keys (1 Hz a press, 5 Hz with Shift) or the **-1 Hz** and
**+1 Hz** buttons, and rock it back and forth until you have found:

- where the seat shakes hardest: press **Set as strongest**. Effect pitches are
  centred on that frequency.
- where knocking or bottoming-out stops, coming up from the bottom: press
  **Set as lowest**.
- where the seat still answers firmly, coming up from the lowest: press
  **Set as hums start**. With the tone on **Steady**, move it up from the
  lowest frequency until the seat stops feeling faint and deep and starts
  answering firmly. G-force, thrust and the other steady hums never play
  below **Steady hums start at**, while hits, explosions and collisions still
  reach down to the lowest frequency for their depth. It can sit anywhere from
  the lowest to the strongest frequency; until you set it, it follows the
  lowest frequency, and nothing changes. Once set, it stays put when you lower
  the lowest frequency later; drag its mark below the lowest (or step it there
  with the arrow keys) and it follows the lowest frequency again.
- where the shake turns into an audible buzz: press **Set as highest**.

The strip above the slider shows the result: the amber bars are the lowest and
highest frequency, the diamond the strongest, the number under the strip where
the steady hums start, and the line the tone. You can also drag those marks
directly, or focus one and use the arrow keys.

**Pulsed** turns the tone into a short thump every half second, which is closer
to how guns and impacts feel and easier on the shaker than a steady tone.
**Tone volume** sets how strong it plays; start low. **Sweep the range** moves the
tone from 10 to 100 Hz over 30 seconds by itself; grab the slider and it stops
where you are. To spare the shaker, the tone stops by itself after 20 seconds
without a change.

The slider levels you start with were tuned on a Dayton BST-1 under one seat
and checked with a phone lying on that seat. The frequency defaults (22 to 70 Hz,
centred on 31) are only a starting point: tune them to your own seat.
Speed, Engine idle, Hit rumble, Quantum hum, Footsteps, Jump landings and Heartbeat start
switched off. A shaker's rated
range is measured unmounted; what you feel depends on the seat it is bolted
to, and on how low your amplifier goes.

If your amplifier has its own low-pass or crossover knob, set it at or above the
page's highest frequency, or it will thin out the upper effects.

## Tuning without the game

On the Recordings tab, press **Start recording**, play for a while, stop the
recording, and then **Play** it from the list. The recording is fed through the
effects at its original pace, so you can move sliders and hear the result at your desk.
Recordings are large (expect several hundred MB an hour) and live in `captures\` in the data folder;
**Delete** beside each one removes it for good, after asking.

`tools/fake_game.py` plays a 27-second scripted session through the real TLS
connection. The effects it covers play once (Footsteps, Heartbeat and Engine idle
only if you have switched them on). It does not cover Explosions,
Incoming hits, VTOL thrusters, Turret turning, Jump landings or Suit
thrusters. It is useful for checking the chain end to end. Run it with the app's own Python:

```powershell
& "$env:USERPROFILE\.sc-shaker\venv\Scripts\python.exe" tools\fake_game.py --cert "$env:LOCALAPPDATA\SC Shaker\data\certs\livemotion.crt"
```

(That path is the git clone's Python; `--cert` is the app's certificate in the
data folder.) Do it while the game is not connected, or the two streams mix.

## The control page

The page at <http://127.0.0.1:8765/> is full width. A bar across the top of
every tab shows whether you are connected to Star Citizen (and the ship you are
flying), the setup chip, the update line, **Report a bug** and **Mute**. A red
banner under the bar shows a failing setup check on every tab. Below it are
four tabs; the last one you used is remembered.

- **Effects**: the live signal to the shaker, then four columns. *Weapons and
  hits* (Ship guns, Missile launches, Countermeasures, Explosions, Collisions,
  Incoming hits, Hit rumble, Turret turning). *Flight* (G-force, Turning, Thrust, Boost, Speed,
  Atmosphere, VTOL thrusters,
  Quantum travel, Quantum hum, Jump points, Jump tunnel). *Ship systems* (Engine idle, Power
  up and down, Landing gear, Touchdown, Seats and flight mode), with *On foot and EVA*
  (Your weapons, Beam weapons, Tractor beam, Footsteps, Jump landings, Suit thrusters,
  Heartbeat) under it.
  **Mix** is the last column. Quantum travel is the drive winding up as the jump
  starts and the thump as you drop out; Quantum hum is the hum in between, so it
  can be turned down or off on its own. Jump points is the gate (the pull as you
  near it, the moment you enter, and coming out the far side); Jump tunnel is
  everything inside, its surge and its buffets. The long steady parts (Quantum
  hum, Jump tunnel) each have a slider, so they can be turned down without
  losing the moments around them. Each row has a slider, **On/Off** and **Test**; point at the
  **?** after the effect's name to see what you will feel. On a 1920 x 1080 screen at 100% display scaling it fits
  without scrolling.
- **Shaker setup**: **Sound card** (the output, **Send to** both channels, left
  or right, and **Look for sound cards again**) and **Tune to your seat** (see
  below).
- **Recordings**: **Start recording**, and the list of recordings with **Play**
  and **Delete**.
- **App**: the version and **Check for updates**, **Check for updates every
  day**, **Start with Windows**, **Save to a file** and **Load from a file** for
  your settings, **Report a bug**, **Game connection** (what the game has sent
  so far) and **Setup checks**.

### The options

These sit next to the slider they change. They were tested as an A/B box in the
0.3.0.1 test build and are ordinary settings now, with the defaults the test settled on.

- **Bigger hits feel deeper** (Weapons and hits, on). Incoming hits,
  explosions and collisions are pitched by strength, about 15% higher for the
  weakest and 15% lower for the strongest.
- **Incoming hits cut through** (Weapons and hits, off). Your own gun kicks play
  at 30% while an incoming hit, an explosion or a collision is ringing.
- **Drops the tone** (G-force, on). Pulling G slides the shared tone down
  towards **Steady hums start at** (the bottom of the band, unless you set
  it). There is little room when that is close to the centre.
- **Flutter / Steady** (Turning, Steady). Steady is a plain tone; Flutter is the
  7 Hz flutter, at the same average loudness.
- **Smooth / Rough** (Thrust, Rough). Rough lets the pitch of the tone wander by
  up to about 2 Hz with thrust. It stays inside the band.
- **Keep at most N hums at once** (Flight, Off; 1 to 6). With a number set,
  within each section at most that many steady hums play. The rest glide out
  over about 0.4 s. See below for which ones stay.

G-force builds with the G: subtle at first, full strength at high G (its level
follows the square of the G, not a straight line, so light turns are lighter
than in 0.3.0).

### Which ones win

**Which ones win**, a closed panel under the hum limit in Flight, is the order
that decides which hums play when more would play than you allow. Drag a hum up
or down, or use its **▲** and **▼** buttons. Hums higher in the list win, unless
a lower one is much stronger: a hum that is already playing gets a 1.5x head
start, so two close ones do not trade places all the time. A hum you are
testing always plays. A hum that is switched off takes no place; one that is
only turned down keeps its place. The list holds the ship hums (G-force,
Turning, Thrust, Boost, VTOL thrusters, Turret turning, Hit rumble, Quantum hum, Jump points,
Jump tunnel, Speed, Engine idle). On foot there are three hums (Beam weapons, Tractor beam, Suit thrusters), so no list.

### The Mix sliders

- **Overall strength**: how strongly everything reaches the shaker.
- **Hits push the hum down**: how far a hit, an explosion, a collision or a
  landing pushes the steady hums down, so the hit stands out.
- **Your guns push the hum down** (25 by default): how far your own guns (ship
  guns and the gun in your hands) push the hums down. At 0 turning and thrust
  stay felt while you fire. The deeper of the two applies. Everything else
  (missiles, ship systems, footsteps, heartbeat) pushes them down by 30% of
  **Hits push the hum down**. The dip holds 0.15 s after the latest strong thud
  (0.45 s inside a burst) and releases over 0.15 s. A crash that ends the flight
  always stops the ship hums with the impact.

### Comparing

The best way to compare is **Play** on the Recordings tab. Pick a busy
recording, start it, and change one option at the same moment each time.

## Settings

Everything on the page is saved to `shaker.json` in the data folder
(`%LOCALAPPDATA%\SC Shaker\data`). Your slider levels carry over when you update; the A/B positions from the
0.3.0.1 test build are reset to the defaults under "The options" above. One
block is not on the page:

```json
"reference": { "accel": 120, "speed": 300, "turn_rate": 1.5, "turret_rate": 1.4,
               "recoil": 0.06, "impact": 10, "hit_damage": 0.05, "bump": 100,
               "gforce": 200, "landing": 12, "eva_thrust": 12, "wreck": 40 }
```

These say what counts as full strength for each telemetry value: thrust in
m/s², speed in m/s, rotation in rad/s. The ship is taken to have hit something
when it accelerates `bump` m/s² harder than its thrusters asked for; lower it
to feel lighter scrapes. `wreck` is the speed, in m/s, lost in a single frame
that counts as a full-strength impact. Also:

- `turret_rate`: how fast a turret turns, in rad/s (a fast turn reads 1.4).
- `impact`: only sizes an explosion that arrives without the game's own intensity.
- `hit_damage`: the damage of a full-strength hit on your ship (a light hit
  reads 0.0005, the heaviest recorded 0.12).
- `gforce`: sustained acceleration in m/s² (a hard turn reads about 206).
- `landing`: falling speed at touchdown in m/s (a fall that costs health reads about 12).
- `eva_thrust`: the suit thrusters' push (thrusting reads 3.5, braking 8 to 17).

They are estimates from a handful of recordings; if thrust never gets going
in a slow hauler, lower `accel`, and so on. After editing, choose **Reload
settings file** from the tray icon; do not move a slider in between, or the page
saves over your edit.

## Options

| Flag | |
|---|---|
| `--port 51666` | port the game connects to; must match the connector config |
| `--ui-port 8765` | port for the control page |
| `--ui-host 0.0.0.0` | let a tablet or phone on your network open the page |
| `--open` | open the control page on start (it opens by itself on the very first start) |
| `--no-tray` | no notification-area icon; run in a console until Ctrl+C |
| `--replay FILE` | replay a recording from the data folder's `captures\` on start |

Flags given to `run-shaker.bat` are passed on. The app logs to `shaker.log` in
the data folder.

## Making a release

Pushing a version tag publishes the release automatically; there is no
manual step after the push, so the tag is the go-ahead.

1. Set `__version__` in `shaker/__init__.py` to the new version and write the
   release notes in `docs/releases/<version>.md` (for example
   `docs/releases/0.2.1.md`). Commit and push.
2. Tag the commit `v` plus exactly that version (`v0.2.1` for `0.2.1`) and
   push the tag: `git tag -a v0.2.1 -m "SC Shaker 0.2.1"`, then
   `git push origin v0.2.1`.
3. The `release` workflow (`.github/workflows/release.yml`) then runs the
   fast tests on Windows, refuses a tag that differs from `__version__`, and
   publishes the release "SC Shaker <version>" with `installer/install.ps1`
   and `installer/Install-SC-Shaker.bat` attached and the notes file as its
   text (GitHub's generated notes if there is none). If the tests or the
   version check fail, nothing is released. GitHub adds the source zip that
   the installer and **Update now** download. Watch it under the repository's
   Actions tab; running the workflow by hand there does a dry run (tests only).
4. If `shaker/requirements.txt` raises the minimum version of a package the
   app already has loaded while it runs, the release notes must say to run the
   installer again, not **Update now**: the running app holds those files open,
   and the installer closes it before installing.

## What is not known yet

The effect mapping rests on upstream's recording (on foot, then a Hornet) and
two in an Arrow on 2026-12-03. Those identified ship gun shots (event 5),
missile launches (event 6), the landing gear, and what the ship-frame fields
really hold. The notes at the top of `shaker/telemetry.py` have the details.

The Arrow's crash sent no impact event, so a ship collision is also detected
from acceleration the thrusters did not ask for, sized by the speed lost.

Ship guns send their size with every shot (a fighter's guns read about 0.03, a
heavy turret 0.125), and the kick follows it. A countermeasure launch arrives as
the same event marked as another kind, twice at once, and plays as
Countermeasures. A hit on the ship carries the damage the shields took; for the
hull it carries a running total per part, so a hull hit is sized by what it
added. The value that used to size hits turned out to be where on the ship the
hit landed. A remote turret station is said to post no per-shot event, only the
shot flag of the recoil stream; that case plays as Ship guns while the game
says you are operating a turret, but has not been recorded here. Several of
these meanings were first written down in the field list of the
SC-Motion-Haptic-Bridge project (github.com/DMUSER15/SC-Motion-Haptic-Bridge)
and were checked against our own recordings before use.

The game also sends vibration channels of its own, each from 0 to 1. Three
are played as they come: Boost (a flag, felt only while the engines push at
least 20 m/s², because it also blips as the gear starts moving on a planet),
Hit rumble (a shake of about 0.15 s after each hit, which stacks up under
heavy fire; it doubles Incoming hits, so it starts switched off) and
Atmosphere (it builds with speed through air: about 0.26 flying fast low
down and 0.88 at the height of a re-entry recorded on 2026-12-14, so 0.9 is
taken as full).

A landing on the gear, recorded the same day, shows as a single frame in which
the ship's acceleration jumps (by 39 and 63 m/s² in two gentle landings) while
it loses most of its speed; that plays as Touchdown, sized by the jump. Lifting
off jolts as well but gains speed, and is left alone. A missile that destroyed
the ship arrived as the game's own impact event and the leave-vehicle event at
the same moment, with no hit event before it, and plays as a full-strength
explosion. A missile hit the ship survives has not been recorded.

Every gun on a ship posts the per-shot event, whoever fires it: point defence
and other turrets too, even while you walk around inside. Recordings of
2026-12-14 in a large ship showed hundreds of such shots. A shot is taken as
yours only while your own shot flag (in the recoil stream) is up, which held
for every recorded shot fired from a pilot's or a gunner's seat; on foot the
event is never yours.

A gun in your hands posts only the recoil stream. A recording of automatic fire
(2026-12-14) showed the shot flag staying up through each burst, with one pulse
in the recoil reading per shot, about ten a second; each rise after a fall is
played as a shot. A tractor beam, recorded on 2026-12-06, holds the flag up
too, but with a low reading and no pulses (0.02 pulling something, next to
nothing holding air): a flag that stays up with no shot for 0.3 s plays as
Tractor beam. A beam weapon, recorded on 2026-12-14, holds the flag up with a
high reading (0.05 to 0.07) and a ripple of about ten a second that never
falls away; a rise from more than half the last peak is taken as that ripple,
not a shot, and it plays as Beam weapons, following the reading. The game
posts an event for a grenade throw, which nothing here uses yet, and nothing
that could be found for the grenade going off. Single hand-held shots and
other multitool beams have not been recorded. Footsteps and
the game's own impact event (8) turned up again in the recordings of
2026-12-04 and 05 below, event 8 with explosions rather than a crash.

A fourth recording, in an Origin M80, covered a jump point and a quantum jump.
The game sends its own shake strength for a jump point (the approach, the
entry, the tunnel and the exit): Jump points follows the approach, the entry
and the exit, and Jump tunnel follows the tunnel. Quantum
travel has no signal of its own: it is recognised by the ship frame freezing
for the length of the jump, so the effect starts about a quarter of a second
after the drive engages, and the spool-up before that cannot be felt. Both
have been seen once each, in one ship.

That recording also showed that hard braking from high speed and the pull of a
jump point push the ship harder than its thrusters asked, for many frames in a
row. A collision is now only a spike that is over within three frames.

Recordings on 2026-12-04 and 05, in Arena Commander, on foot and in an ANVL
Asgard turret, identified hits on your ship (event 7, with a strength and a
direction), the game's own intensity for an explosion (event 8), the turret's
turn rate (event 11), the VTOL position, and what the on-foot event (12) holds:
off the ground, zero-g, EVA, velocity, suit thruster push and heart rate. Which
foot is stepping, and how hard, comes from event 16. G-force and engine idle
are worked out here from the ship's motion; the game sends nothing for them,
nor for fall damage. The game also flags boosting, which nothing here uses yet.

Still not recorded: ground vehicles (waiting for the 5.0 changes), grenade
throws, and being hit while on foot. A spawn freezes the ship frame with every
value exactly zero, and only a freeze with non-zero values counts as quantum
travel. A real quantum jump recorded after that fix (about 94 s of travel)
played the wind-up as the jump started, the hum throughout, and the drop-out
on arrival. The game sends nothing while the drive spools up, so the wind-up
plays as the jump itself begins.

The **Game connection** list on the App tab shows which event
types your own sessions produce; unnamed ones there are the candidates for new
effects. To identify one, record a session doing one distinct thing at a time
with a pause between, and compare the times.
