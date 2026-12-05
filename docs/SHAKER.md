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

## Run it

Double-click the **SC Shaker** shortcut on the Desktop (`make-shortcut.bat`
creates it), or `run-shaker.bat`. The first start opens a setup window for about
a minute while Python packages are installed under `%USERPROFILE%\.sc-shaker`.
After that it starts at once, with no window.

The icon in the notification area is the sign that it is running:

| Icon | |
|---|---|
| grey | running, waiting for Star Citizen |
| amber | Star Citizen is connected |
| red | muted |

Double-click the icon for the control page at <http://127.0.0.1:8765/>.
Right-click it for Mute and Quit. Opening the shortcut while the app is already
running opens the control page instead of starting a second copy.

**Start the app before the game.** The game connects once, while it loads, and
does not try again. If the game was already open, restart it. The same goes for
quitting and restarting the app mid-game: the game did not come back within
three minutes when this was tried, so leave the app running while you play.

To pick up a change without losing the game, right-click the tray icon and
choose **Reload settings file**. That loads `shaker.json` and the effect code
(`settings.py`, `engine.py`, `telemetry.py`, `audio.py`) again while the game
stays connected, and an open control page refreshes itself. If the new code has
a mistake in it, the reload is refused and the old code keeps running. Changes
to `app.py`, `web.py`, `tray.py` or `__main__.py` still need a full restart.
`POST /api/reload` does the same from a script.

To start it with Windows instead, run `make-shortcut.bat startup`. To undo
that, delete "SC Shaker" from the folder that `shell:startup` opens.

If this folder is moved, run `make-shortcut.bat` again.

D-BOX's own programs (HaptiSync Center, Motion Engine) do not need to be
running. This app answers the game in their place.

### One-time setup

Already done on the machine this was built on, which has D-BOX HaptiSync Center
1.4.0 (its `dbxLive64.dll` is version 2.0.0.20040). From an administrator prompt:

```bash
sh scripts/make_cert.sh
python tools/patch_connector.py --apply --app-key StarCitizen --port 51666
```

This follows upstream's `docs/MANUAL.md`. `--apply` needs the D-BOX HaptiSync
Center to be installed, since that is where D-BOX's `dbxLive64.dll` comes from;
the file is not in this repository. It changes two folders under
`C:\ProgramData\D-BOX\Gaming\LiveMotion\`, and nothing in the game's own folder:

- `StarCitizen\` is created, holding the D-BOX library the game loads.
- `LiveMotionConnector\` has its `LiveMotionConnector.config` and
  `livemotion.crt` replaced, so the library dials this app (port 51666) instead
  of D-BOX's Motion Engine (port 61666). The originals are kept beside them as
  `*.sc-api-backup`.

`--provision` alone is not enough: the library reads its address and
certificate from `LiveMotionConnector\`, not from `StarCitizen\`.

To put D-BOX back as it was, from an administrator prompt:

```bash
python tools/patch_connector.py --restore
```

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
starting point. Footsteps and Heartbeat start switched off. A shaker's rated
range is measured unmounted; what you feel depends on the seat it is bolted
to, and on how low your amplifier goes.

If your amplifier has its own low-pass or crossover knob, set it at or above the
page's highest frequency, or it will thin out the upper effects.

## Tuning without the game

Press **Record session**, play for a while, stop the recording, and then
**Replay** it from the list. The recording is fed through the effects at its
original pace, so you can move faders and hear the result at your desk.
Recordings are large (expect several hundred MB an hour) and live in `captures/`;
**Delete** beside each one removes it for good, after asking.

`tools/fake_game.py` plays a 27-second scripted session through the real TLS
connection, with every effect in it once (Footsteps and Heartbeat only if
you have switched them on), which is useful for checking the chain end to end. Run it with the app's own Python:

```powershell
& "$env:USERPROFILE\.sc-shaker\venv\Scripts\python.exe" tools\fake_game.py
```

Do it while the game is not connected, or the two streams mix.

## Settings

Everything on the page is saved to `shaker.json` beside this repository's
`scapi/` folder. One block is not on the page:

```json
"reference": { "accel": 120, "speed": 300, "turn_rate": 1.5, "recoil": 0.06,
               "impact": 10, "bump": 100, "wreck": 40 }
```

These say what counts as full strength for each telemetry value: thrust in
m/s², speed in m/s, rotation in rad/s. The ship is taken to have hit something
when it accelerates `bump` m/s² harder than its thrusters asked for; lower it
to feel lighter scrapes. `wreck` is the speed, in m/s, lost in a single frame
that counts as a full-strength impact. They are estimates from
recordings in two light fighters; if thrust never gets going in a slow hauler,
lower `accel`, and so on. After editing, choose **Reload settings file** from
the tray icon; do not move a fader in between, or the page saves over your edit.

## Options

| Flag | |
|---|---|
| `--port 51666` | port the game connects to; must match the connector config |
| `--ui-port 8765` | port for the control page |
| `--ui-host 0.0.0.0` | let a tablet or phone on your network open the page |
| `--open` | open the control page on start (it opens by itself on the very first start) |
| `--no-tray` | no notification-area icon; run in a console until Ctrl+C |
| `--replay FILE` | replay a recording from `captures/` on start |

Flags given to `run-shaker.bat` are passed on. The app logs to `shaker.log` in
this folder.

## What is not known yet

The effect mapping rests on upstream's recording (on foot, then a Hornet) and
two in an Arrow on 2026-12-03. Those identified ship gun shots (event 5),
missile launches (event 6), the landing gear, and what the ship-frame fields
really hold. The notes at the top of `shaker/telemetry.py` have the details.

The Arrow's crash sent no impact event, so a ship collision is also detected
from acceleration the thrusters did not ask for, sized by the speed lost.

Hand-held weapons, footsteps and the game's own impact event have only been
seen in upstream's recording.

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

Being shot at and ground vehicles have not been identified. The game also
flags boosting, which nothing here uses yet.
The "Received from the game" list on the page shows which event
types your own sessions produce; unnamed ones there are the candidates for new
effects. To identify one, record a session doing one distinct thing at a time
with a pause between, and compare the times.
