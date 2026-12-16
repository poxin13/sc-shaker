# SC Shaker

Feel Star Citizen through a single bass shaker. A small Windows app that takes
the haptic telemetry the game already sends out and turns it into low-frequency
sound for a tactile transducer bolted to your seat. No SimHub, no D-BOX
hardware.

<img src="../docs/control-page-live.png" alt="The SC Shaker control page on its Effects tab while the bundled test session plays: the live signal to the shaker drawn as a trace, and a slider for each effect in four columns" width="820">

```
Star Citizen --> D-BOX's own connector --> SC Shaker --> sound card --> amp --> shaker
```

> [!WARNING]
> **Use this at your own risk. It is not known whether Cloud Imperium Games
> allows it.** Star Citizen's D-BOX integration is meant for D-BOX's own
> software and hardware. This project points D-BOX's connector at a different
> program instead. It does not inject into the game, read its memory or change
> its files, but nobody at CIG has said this use is acceptable, and the right
> way to ask has not been found yet. Until that is settled, treat it as
> something that could be against the game's terms of service and could put
> your account at risk. If that worries you, wait. This notice stays here
> until there is an answer.

What you feel:

| In a ship | On foot |
|---|---|
| Ship guns, one kick per shot, harder for bigger guns | Hand-held weapon recoil |
| Missile launch | Beam weapons, a rumble while the beam fires |
| Countermeasures, a light thump per launch | Tractor beam, a soft hum while it pulls |
| Explosions, sized by the game's own intensity | Footsteps (off until you switch it on) |
| Incoming hits, sized by the damage, harder on the hull | Heartbeat (off until you switch it on) |
| Collisions, sized by the hit | Jump landings, harder the further you fell (off until you switch it on) |
| Hit rumble, the game's own shake under fire (off until you switch it on) | Suit thrusters |
| Thrust, boost and turning | |
| VTOL nozzles tilting | |
| Turret turning, by how fast you turn | |
| G-force in hard turns and burns | |
| Speed (off until you switch it on) | |
| Atmosphere, a rumble that builds with speed through air | |
| Engine idle (off until you switch it on) | |
| Landing gear travelling and locking | |
| Touchdown, a thump as the gear meets the ground | |
| Quantum travel: the drive winding up and dropping out; the hum in between has a slider of its own (off until you switch it on) | |
| Jump points: the pull at the gate, entering and leaving, with the tunnel on a slider of its own | |
| Power up and down | |
| Taking or leaving a seat | |

Each effect has its own slider and on/off switch on a local control page (point
at the **?** after an effect's name to see what you will feel), along with a
sound card picker, a live tone to tune to your seat (to find what your shaker
and seat respond to, and where the steady hums should start), and session
recording so you can tune at your desk.
The picture above is the control page during the scripted test session
described under [Try it without the game](#try-it-without-the-game); the whole
page is shown [further down](#the-control-page).

## Where it comes from

This is a fork of [m1ndgames/sc-api](https://github.com/m1ndgames/sc-api), and
all of the hard part is theirs. Star Citizen has a built-in integration for
D-BOX motion seats. sc-api worked out that link: it stands in for D-BOX's
Motion Engine, receives what the game sends, and decodes it. Upstream then
feeds SimHub.

SC Shaker adds one folder, [`shaker/`](../shaker), that skips SimHub and
synthesises the shaker signal directly. That suits a rig with one transducer,
where SimHub is more than is needed.

It drives a single shaker because one shaker is the hardware it was built and
tested on, not because the approach stops there. Every effect is already
generated separately before being mixed, so sending different effects to
different shakers is a reasonable thing to add; it just hasn't been, because
there is nothing here to test it on. Along the way a few more of the game's
unnamed events were identified from recordings (ship gun shots, missile
launches, landing gear, ship power, jump points, quantum travel); the notes
are at the top of
[`shaker/telemetry.py`](../shaker/telemetry.py).

Upstream's own documentation is unchanged: [README.md](../README.md) for how
the protocol works, [docs/MANUAL.md](../docs/MANUAL.md) for its setup.

## What you need

- Windows 10 or 11 (64-bit), and Star Citizen
- The **D-BOX HaptiSync Center**, a free download from D-BOX. It supplies
  `dbxLive64.dll`, the connector the game loads. That file is D-BOX's and is
  not in this repository. None of D-BOX's programs need to be running
  afterwards. Download version 1.4.0, the one this was tested with:
  [HSC_1.4.0_setup.exe](https://www.d-box.com/hubfs/Software-Downloads/HSC_Releases/HSC_1.4.0_setup.exe).
  Newer versions have not been tried.
- A bass shaker and amplifier on a sound output of their own. A cheap USB
  sound card is ideal, so game audio stays on your normal one.

You do not need to install Python or Git. The installer brings its own copy of
Python and keeps everything in one folder.

### Tested with

Built and tested on one machine, in December 2026:

| | |
|---|---|
| D-BOX HaptiSync Center | 1.4.0 |
| D-BOX connector it installs (`dbxLive64.dll`, "Live Motion Connector") | 2.0.0.20040 |
| Shaker | Dayton Audio BST-1 |
| Amplifier | Fosi Audio M04 |
| Sound card | Behringer UCA202 |
| Ship | Anvil Arrow |

Other HaptiSync Center versions have not been tried. If D-BOX changes the
connector, `python tools/patch_connector.py --status` reports whether your copy
is the one upstream's tool recognises.

## Install

1. Install the D-BOX HaptiSync Center (link above). You don't need to open it.
2. Download **`Install-SC-Shaker.bat`** from the
   [latest release](https://github.com/poxin13/sc-shaker/releases/latest) and
   double-click it. Or, if you prefer, paste this into PowerShell:

   ```powershell
   irm https://github.com/poxin13/sc-shaker/releases/latest/download/install.ps1 | iex
   ```

3. Follow the red banner at the top of the page that opens. It shows what
   is still missing and has a button for each fix: **Set up connector**
   (Windows asks for permission once) and **Choose a sound card**.
4. Turn the amplifier right down, press **Test** on Collisions, and bring the
   amplifier up until that thump is as strong as you ever want it.
5. Start Star Citizen. The bar at the top of the page reads "Connected to Star Citizen".

**Windows may warn about the .bat file.** A downloaded file from a publisher
Windows doesn't know shows "Windows protected your PC". The file is a short,
readable script that downloads and runs `install.ps1` from the same release, so
you can open it in Notepad first. To go ahead, choose **More info**, then
**Run anyway**. The PowerShell one-liner above is the alternative.

It installs into `%LOCALAPPDATA%\SC Shaker` and adds **SC Shaker** to the
Desktop and Start Menu. It needs no administrator rights; the only
administrator step is the connector, behind a Windows prompt. Your settings,
certificates, recordings and log are in `%LOCALAPPDATA%\SC Shaker\data`.

**Start SC Shaker before the game, to be safe.** The game connects each time it
sets up D-BOX (its `Game.log` says "DBOX successfully initialized"), not only at
launch. A game that was already running connects the next time it sets up
D-BOX, usually when you load into the universe. Restarting the game is the
sure way.

> [!IMPORTANT]
> Installing or updating D-BOX's own Star Citizen haptic code in HaptiSync
> Center resets the connector: it re-creates D-BOX's Star Citizen folder and
> removes SC Shaker's settings there. Afterwards press **Set up connector** in
> the red banner at the top of the page (or in the App tab's setup checks) again.

### What it talks to

The app and installer contact only GitHub (the update check and downloads), the
official Python package on NuGet (the installer) and PyPI (installing the app's
Python packages). There is no telemetry. The daily update check can be switched
off on the control page.

## Updating

The control page tells you when a new version is out; press **Update now**.
Running the installer again also updates it and keeps your settings.

## Uninstall

Choose **Uninstall SC Shaker** in the Start Menu, or remove it under Apps &
features. It asks whether to keep your settings and recordings, and if it had
changed D-BOX's connector settings it asks Windows for permission to put them
back.

## Reporting a problem

Open a [New issue](https://github.com/poxin13/sc-shaker/issues/new/choose) and
pick **Bug report**. It lists what to include. The most useful part is the
report: on the control page press **Report a bug** (in the bar at the top, or on
the App tab), or right-click the tray icon and choose **Report a bug (copies
your setup details)**, and paste it into the issue.

## Developers: running from a git clone

This is the manual route, for working on the code.

1. Install the D-BOX HaptiSync Center. You don't need to open it.
2. Install **Python 3.11 or newer** (on your PATH) and **Git for Windows**.
3. Clone this repository.
4. In **Git Bash**, from the repository folder, create the certificate the
   game's connector will trust:

   ```bash
   sh scripts/make_cert.sh
   ```

5. In an **administrator** terminal, from the repository folder, point the
   connector at this app:

   ```powershell
   python tools/patch_connector.py --apply --app-key StarCitizen --port 51666
   ```

   This changes two text files under `C:\ProgramData\D-BOX\Gaming\LiveMotion\`
   and keeps the originals beside them. Nothing in the Star Citizen folder is
   touched.
6. Double-click `run-shaker.bat`. The first start spends about a minute
   installing Python packages into `%USERPROFILE%\.sc-shaker`, then puts an
   icon in the notification area and opens the control page.
   `make-shortcut.bat` adds a Desktop shortcut.

A clone uses the same data folder as the installed app
(`%LOCALAPPDATA%\SC Shaker\data`) and moves its old files there on the first
start. To undo the connector change, run as administrator:

```powershell
python tools/patch_connector.py --restore
```

### Try it without the game

Steps 2, 3 and 6 are enough for this; no D-BOX software or game needed, and
the app makes its own certificate on its first start. With the app running,
play a 27-second scripted session through the same encrypted connection the
game uses. It walks, fires a hand-held burst, takes off, raises the gear, fires
the ship's guns and a missile, flies a jump point, makes a quantum jump and
crashes, so the effects it covers play once. It does not cover Explosions,
Incoming hits, VTOL thrusters, Turret turning, Jump landings or Suit thrusters.
Speed, Engine idle, Hit rumble, Quantum hum, Footsteps, Jump landings and Heartbeat start
switched off; turn them on
first to feel those too.

```powershell
& "$env:USERPROFILE\.sc-shaker\venv\Scripts\python.exe" tools\fake_game.py --cert "$env:LOCALAPPDATA\SC Shaker\data\certs\livemotion.crt"
```

## The control page

This is a fresh install once a sound card has been chosen. The slider levels
are the ones tuned on the rig under "Tested with", checked with a phone lying on
the seat. The frequency band is only a starting point. Expect to adjust both
for your own shaker and seat.

<img src="../docs/control-page.png" alt="The SC Shaker control page: a top bar with the connection, setup and update status, four tabs (Effects, Shaker setup, Recordings, App), and on the Effects tab a slider with On/Off and Test buttons for each effect" width="700">

The **Shaker setup** tab picks the sound card and tunes the page to your seat in
four steps, with a live tone: the lowest frequency, where the steady hums start,
the strongest and the highest. Hits and explosions use the whole range; G-force,
thrust and the other steady hums stay at or above where they start.

<img src="../docs/shaker-setup.png" alt="The Shaker setup tab: the sound card and where to send the signal, then Tune to your seat with the tuning tone, its volume, and four numbered steps (lowest frequency, where steady hums start, strongest, highest), each with a button to set it from the tone and a strip showing the marks" width="700">

## Good to know

- It does not inject into the game, read its memory or change its files. The
  game loads D-BOX's own signed connector, unmodified, and that connector is
  told to talk to this app. Upstream's manual explains why the connector must
  never be replaced with a custom build.
- This is a hobby project, not affiliated with or approved by Cloud Imperium
  Games or D-BOX. See the warning at the top of this page.
- The effect mapping comes from a handful of recordings in a few ships (an
  Arrow, an M80, a Hornet and an Asgard turret) and on foot. Ground vehicles
  are not identified yet.
- Day-to-day use, tuning and the full list of limits are in
  [docs/SHAKER.md](../docs/SHAKER.md).

## Licence

[PolyForm Noncommercial 1.0.0](../LICENSE.md), the same as upstream.
Noncommercial use only.

Required Notice: Copyright m1ndgames (https://github.com/m1ndgames/sc-api)
