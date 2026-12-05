# SC Shaker

Feel Star Citizen through a single bass shaker. A small Windows app that takes
the haptic telemetry the game already sends out and turns it into low-frequency
sound for a tactile transducer bolted to your seat. No SimHub, no D-BOX
hardware.

<img src="../docs/control-page-live.png" alt="The SC Shaker control page while the bundled test session plays: the signal going to the shaker drawn as a trace, and a fader for each effect" width="820">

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
| Ship guns, one kick per shot | Hand-held weapon recoil |
| Missile launch | Footsteps (off until you switch it on) |
| Collisions and hard landings, sized by the hit | Heartbeat (off until you switch it on) |
| Thrust, speed and maneuvering | |
| Landing gear travelling and locking | |
| Quantum travel: the drive winding up, the jump, dropping out | |
| Jump points: the pull at the gate and the tunnel's buffeting | |
| Power on and off | |
| Taking or leaving a seat | |

Each effect has its own fader and on/off switch on a local control page, along
with a sound card picker, a live tuning tone for finding what your shaker and
seat respond to, and session recording so you can tune at your desk.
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

- Windows 10 or 11, and Star Citizen
- The **D-BOX HaptiSync Center** (a free download from D-BOX; tested with
  version 1.4.0). It supplies `dbxLive64.dll`, the connector the game loads. That file is D-BOX's and is
  not in this repository. None of D-BOX's programs need to be running afterwards.
- **Python 3.11 or newer**, on your PATH
- **Git for Windows**, for Git Bash and the OpenSSL that comes with it
- A bass shaker and amplifier on a sound output of their own. A cheap USB
  sound card is ideal, so game audio stays on your normal one.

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

1. Install the D-BOX HaptiSync Center. You don't need to open it.
2. Clone this repository.
3. In **Git Bash**, from the repository folder, create the certificate the
   game's connector will trust:

   ```bash
   sh scripts/make_cert.sh
   ```

4. In an **administrator** terminal, from the repository folder, point the
   connector at this app:

   ```powershell
   python tools/patch_connector.py --apply --app-key StarCitizen --port 51666
   ```

   This changes two text files under `C:\ProgramData\D-BOX\Gaming\LiveMotion\`
   and keeps the originals beside them. Nothing in the Star Citizen folder is
   touched.
5. Double-click `run-shaker.bat`. The first start spends about a minute
   installing Python packages into `%USERPROFILE%\.sc-shaker`, then puts an
   icon in the notification area and opens the control page.
   `make-shortcut.bat` adds a Desktop shortcut.
6. On the control page, choose the sound card your amplifier is on. Turn the
   amplifier right down, press **Test** on Impacts, and bring the amplifier up
   until that thump is as strong as you ever want it.
7. Start Star Citizen. **The app has to be running first**: the game connects
   once while it loads. The page's top line reads "Star Citizen connected".

## Try it without the game

Steps 2, 3 and 5 are enough for this; no D-BOX software or game needed. With
the app running, play a 27-second scripted session through the same encrypted
connection the game uses. It walks, fires a hand-held burst, takes off, raises
the gear, fires the ship's guns and a missile, flies a jump point, makes a
quantum jump and crashes, so every effect plays once. Footsteps and Heartbeat
start switched off; turn them on first to feel those too.

```powershell
& "$env:USERPROFILE\.sc-shaker\venv\Scripts\python.exe" tools\fake_game.py
```

## The control page

This is a fresh install once a sound card has been chosen. The fader positions
and the frequency band are the ones that felt right on the rig under "Tested
with"; expect to adjust them for your own shaker and seat.

<img src="../docs/control-page.png" alt="The SC Shaker control page: an output picker, a master fader, a fader with on/off and test buttons for each effect, and the shaker tuning controls" width="700">

## Undo

```powershell
python tools/patch_connector.py --restore
```

Run that as administrator to put D-BOX's files back, then delete
`%USERPROFILE%\.sc-shaker` and the shortcut.

## Good to know

- It does not inject into the game, read its memory or change its files. The
  game loads D-BOX's own signed connector, unmodified, and that connector is
  told to talk to this app. Upstream's manual explains why the connector must
  never be replaced with a custom build.
- This is a hobby project, not affiliated with or approved by Cloud Imperium
  Games or D-BOX. See the warning at the top of this page.
- The effect mapping comes from a handful of recordings in light fighters.
  Being shot at and ground vehicles are not identified yet.
- Day-to-day use, tuning and the full list of limits are in
  [docs/SHAKER.md](../docs/SHAKER.md).

## Licence

[PolyForm Noncommercial 1.0.0](../LICENSE.md), the same as upstream.
Noncommercial use only.

Required Notice: Copyright m1ndgames (https://github.com/m1ndgames/sc-api)
