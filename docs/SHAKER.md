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
Right-click it for Mute and Quit. Opening the shortcut while the app is already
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

To start it with Windows, use the **Start SC Shaker with Windows** switch in the
App block at the bottom of the control page. (From a git clone, run
`make-shortcut.bat startup` instead; to undo that, delete "SC Shaker" from the
folder that `shell:startup` opens.)

If a git clone's folder is moved, run `make-shortcut.bat` again.

D-BOX's own programs (HaptiSync Center, Motion Engine) do not need to be
running. This app answers the game in their place.

### Setup checklist

The top of the control page has a checklist. It shows only what still needs
doing, each with a button, and reads "Setup looks good." when nothing does:

- **Download D-BOX HaptiSync Center 1.4.0**, if the connector is missing. The
  link is
  <https://www.d-box.com/hubfs/Software-Downloads/HSC_Releases/HSC_1.4.0_setup.exe>.
  1.4.0 is the version this was tested with; newer ones are untested.
- **Set up connector** points D-BOX's connector at this app and its
  certificate (the app makes the certificate itself on its first start).
  Windows asks for permission (administrator) once.
- **Choose a sound card**.

**Copy report** in the same block puts a short description of your setup on the
clipboard, to paste into a bug report. The tray icon has the same thing,
**Copy report for a bug report**.

Installing or updating D-BOX's own Star Citizen haptic code in HaptiSync Center
resets the connector: it re-creates D-BOX's Star Citizen folder and removes SC
Shaker's settings there. Afterwards press **Set up connector** again. It can
also remove the D-BOX library from that folder, possibly only at the next
Windows restart; the game then never connects, and the checklist says "The
game's copy of D-BOX's connector is missing". The same button puts it back.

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

The line at the top of the page shows the version and **Check now**, which
checks on demand, with **Update now** beside them when a new version is on
GitHub. The app checks once a day; **Check for updates daily** in the App block
switches that off. The update check and the
installer talk only to GitHub, the official Python package on NuGet and PyPI.
There is no telemetry.

### Export and import settings

**Export settings** in the App block saves your faders and tuning as a file;
**Import settings** loads one, for moving to another machine or keeping a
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
2. On the page, choose the sound card the amplifier is plugged into.
3. Unmute, then press **Test** on Impacts, the strongest effect.
4. Raise the amplifier volume until that thump is as strong as you ever want
   it, with no knocking or rattling. Leave the amplifier there.

From then on the amplifier knob is the ceiling and the page's faders work below
it. The app's limiter holds its output to 95 % of full scale and turns the level
down rather than clipping, so the calibrated maximum cannot be exceeded.

## What protects the shaker

- **Frequency.** Every effect is built from tones inside the band set by
  "Lowest frequency" and "Highest frequency" (22 to 70 Hz by default). Nothing
  outside it is generated, so there is nothing to filter out.
- **Level.** The limiter, plus the amplifier volume you set above.
- **Heat.** Continuous effects (thrust, speed, maneuvering) default to modest
  levels, and they fade out within half a second if telemetry stops.

## Finding your shaker's range

Under "Shaker tuning", **Play tone** plays one steady tone, in place of the
effects, at the frequency of the slider under the strip. Move it with the
mouse, the arrow keys (1 Hz a press, 5 Hz with Shift) or the **-1 Hz** and
**+1 Hz** buttons, and rock it back and forth until you have found:

- where the seat shakes hardest: press **Use as strongest**. Effect pitches are
  centred on that frequency.
- where knocking or bottoming-out stops, coming up from the bottom: press
  **Use as lowest**.
- where the shake turns into an audible buzz: press **Use as highest**.

The strip above the slider shows the result: the amber bars are the lowest and
highest frequency, the diamond the strongest, and the line the tone. You can
also drag those marks directly, or focus one and use the arrow keys.

**Pulsed** turns the tone into a short thump every half second, which is closer
to how guns and impacts feel and easier on the shaker than a steady tone.
**Tone level** sets how strong it plays; start low. **Auto sweep** moves the
tone from 10 to 100 Hz over 30 seconds by itself; grab the slider and it stops
where you are. To spare the shaker, the tone stops by itself after 20 seconds
without a change.

The defaults (22 to 70 Hz, centred on 31), like the starting position of every
fader, are what felt right on a Dayton BST-1 under one seat; treat them as a
starting point. Footsteps, Heartbeat and Engine idle start switched off. A shaker's rated
range is measured unmounted; what you feel depends on the seat it is bolted
to, and on how low your amplifier goes.

If your amplifier has its own low-pass or crossover knob, set it at or above the
page's highest frequency, or it will thin out the upper effects.

## Tuning without the game

Press **Record session**, play for a while, stop the recording, and then
**Replay** it from the list. The recording is fed through the effects at its
original pace, so you can move faders and hear the result at your desk.
Recordings are large (expect several hundred MB an hour) and live in `captures\` in the data folder;
**Delete** beside each one removes it for good, after asking.

`tools/fake_game.py` plays a 27-second scripted session through the real TLS
connection. The effects it covers play once (Footsteps, Heartbeat and Engine idle
only if you have switched them on). It does not cover Explosions,
Hits taken, VTOL, Turret turning, Landings or EVA thrusters. It is useful for
checking the chain end to end. Run it with the app's own Python:

```powershell
& "$env:USERPROFILE\.sc-shaker\venv\Scripts\python.exe" tools\fake_game.py --cert "$env:LOCALAPPDATA\SC Shaker\data\certs\livemotion.crt"
```

(That path is the git clone's Python; `--cert` is the app's certificate in the
data folder.) Do it while the game is not connected, or the two streams mix.

## Trying new feel (A/B)

This test build adds a box on the control page, **Try new feel (A/B)**. It has
nine switches. Each one changes how one thing feels. A is how it felt in 0.3.0.
B is the new way. All nine start on A. A switch applies the moment you flip it,
so you can flip it while an effect is playing.

1. **Hit rumble.** A hit adds 0.25 s x strength to a rumble (at most 1.5 s).
   The rumble plays under the Hits taken fader. Hits that land while it runs
   add time and do not thud.
2. **Bigger feels deeper.** Hits taken, explosions and impacts are pitched by
   strength, about 15% higher for the weakest and 15% lower for the strongest.
3. **G-force drops the tone.** Pulling G slides the shared tone down towards the
   bottom of the band. There is little room when the bottom of the band is
   close to the centre.
4. **Steady maneuvering.** A plain tone instead of the 7 Hz flutter, at the
   same average loudness.
5. **Rough thrust.** The pitch of the tone wanders by up to about 2 Hz with
   thrust. It stays inside the band.
6. **Incoming hits cut through.** Your own gun kicks play at 30% while a hit
   taken, an explosion or an impact is ringing, or while the hit rumble runs.
7. **Calmer sustained fire.** Full strength for the first 0.3 s of a burst, then
   easing to 40% over the next second, at most about 12 kicks a second. It
   resets after 0.5 s without a shot.
8. **Fewer things at once.** Within each section, at most **Keep at most** hums
   play (1 to 6, default 3). The rest glide out over about 0.4 s.
9. **Steady ducking.** Explosions, impacts, hits taken and landings dip the hums
   by the full Ducking setting. Your own guns (ship guns and the gun in your
   hands) dip them only as far as **Your guns dip the hums** says, 0 by
   default, so turning and thrust stay felt while you fire; the deeper of the
   two dips applies. Everything else (missiles, ship systems, footsteps,
   heartbeat) dips them by 30% of the Ducking setting. The dip holds 0.15 s
   after the latest strong thud (0.45 s inside a burst) and releases over
   0.15 s. A crash that ends the flight stops the ship hums with the impact.

### The hum cap and the order of the rows

**Keep at most** sets how many hums may play at once in each section. Which
ones stay depends on the order of the rows in that section and on how strongly
each is playing. Drag a row up or down, or use its **▲** and **▼** buttons, to
set the order. Rows higher up win. A hum that is already playing gets a 1.5x
head start, so two close ones do not trade places all the time. A hum you are
testing always plays. A hum that is switched off takes no place; one that is
only turned down keeps its place. The hit rumble (switch 1) counts as a hum at
the place of the **Hits taken** row, so moving that row sets the rumble's
priority.

### Updates

The update check and **Update now** sit together at the top of the page.

### Comparing

The best way to compare is **Replay**. Pick a busy recording, start it, and flip
one switch at the same moment each time. Switch 8 and switch 9 are the ones
you will notice most in a busy stretch.

### Installing the test build

Close SC Shaker, then run from the repo folder:

```powershell
powershell -ExecutionPolicy Bypass -File installer\install.ps1 -Source .
```

Start SC Shaker from its shortcut. The test build is version 0.3.0.1. To go
back, run the installer without `-Source`.

## Settings

Everything on the page is saved to `shaker.json` in the data folder
(`%LOCALAPPDATA%\SC Shaker\data`). One block is not on the page:

```json
"reference": { "accel": 120, "speed": 300, "turn_rate": 1.5, "turret_rate": 1.4,
               "recoil": 0.06, "impact": 10, "hit_taken": 15, "bump": 100,
               "gforce": 200, "landing": 12, "eva_thrust": 12, "wreck": 40 }
```

These say what counts as full strength for each telemetry value: thrust in
m/s², speed in m/s, rotation in rad/s. The ship is taken to have hit something
when it accelerates `bump` m/s² harder than its thrusters asked for; lower it
to feel lighter scrapes. `wreck` is the speed, in m/s, lost in a single frame
that counts as a full-strength impact. Also:

- `turret_rate`: how fast a turret turns, in rad/s (a fast turn reads 1.4).
- `impact`: only sizes an explosion that arrives without the game's own intensity.
- `hit_taken`: the size of a hit on your ship (the game reports 2 to 19).
- `gforce`: sustained acceleration in m/s² (a hard turn reads about 206).
- `landing`: falling speed at touchdown in m/s (a fall that costs health reads about 12).
- `eva_thrust`: the suit thrusters' push (thrusting reads 3.5, braking 8 to 17).

They are estimates from a handful of recordings; if thrust never gets going
in a slow hauler, lower `accel`, and so on. After editing, choose **Reload
settings file** from the tray icon; do not move a fader in between, or the page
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

Hand-held weapons have only been seen in upstream's recording. Footsteps and
the game's own impact event (8) turned up again in the recordings of
2026-12-04 and 05 below, event 8 with explosions rather than a crash.

A fourth recording, in an Origin M80, covered a jump point and a quantum jump.
The game sends its own shake strength for a jump point (the approach, the
entry, the tunnel and the exit), and the Wormhole effect follows it. Quantum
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
throws, and being hit while on foot. No real quantum jump has been recorded
since the Arena Commander spawn fix. A spawn freezes the ship frame with every
value exactly zero, and the fix treats only a freeze with non-zero values as
quantum travel. A real jump is covered by tests built by hand, not by a
recording.

The "Received from the game" list on the page shows which event
types your own sessions produce; unnamed ones there are the candidates for new
effects. To identify one, record a session doing one distinct thing at a time
with a pause between, and compare the times.
