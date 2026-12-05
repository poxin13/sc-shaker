# Control page redesign, and the A/B results folded in

Date: 2026-12-05. Branch: `feel-ab` (local). Target release: 0.4.0.

## Why

The owner adjusts SC Shaker by alt-tabbing out of Star Citizen on the same
screen, changing a few sliders, and going back to the game. The control page
has grown to one 880 px column about 5.5 screens tall on a 1920 x 1080
monitor: 31 sliders, over 100 buttons, a temporary A/B box that fills most of a
screen, and wording that does not always say what a control does ("Copy
report", "Ship events", "Tone level", "Received from the game: Nothing
yet."). Finding a slider means scrolling, and the page wastes most of a wide
screen.

The A/B test of nine feel switches is finished except one switch. Its results
become ordinary settings in the same release, so the redesign lays out the
final controls, not a box that is going away.

Success: on the owner's screen, every slider used while playing is visible at
once, each control says plainly what it does, and nothing that works today is
lost.

## Goals

- A full-width page with four tabs: **Effects**, **Shaker setup**,
  **Recordings**, **App**.
- The Effects tab, with all of its panels, fits a full-size browser window on a
  1920 x 1080 screen without scrolling (about 930 px of page height).
- The A/B box goes. The kept choices become settings with the owner's
  defaults, shown next to the slider they change. Two rejected B behaviours are
  removed from the code.
- Every title, subtitle, hint and button is reworded to say what it does, in
  plain words (the table below).
- A setup problem is visible on every tab.

## Non-goals

- New effects or new tuning behaviour.
- A visual restyle: the palette, the type face and the dark look stay.
- A web framework, a build step, or files loaded from the internet.
- Phone layouts. The page should not break on a narrow window (it may become one
  column), but it is designed for a desktop browser.

## Anti-goals (a failure even if it works)

- A setup problem hidden behind a tab the owner is not on.
- Losing behaviour that took fixing: a slider snapping back while it is being
  dragged (the 900 ms hold), lists saved as objects (`merge()` treats arrays as
  values), the update line rebuilding on every poll (it rebuilds only when its
  key changes), the order reverting.
- Losing anyone's slider levels when they update.
- More work per poll than today.

## Constraints

- The page stays one file, `shaker/static/index.html`, plain JavaScript, no
  external resources. `tests/test_page.py` checks it as text and runs `node
  --check` on its script.
- The app's HTTP endpoints stay as they are, except `GET /api/feel`, which goes
  (the page no longer asks for it).
- Settings files from 0.3.0 and from the 0.3.0.1 test build load without error
  and keep every slider level.
- Windows desktop browsers (Edge, Chrome), as opened by the app.
- Project rules: never start the app from a session tool (use the stand-in page
  server in the scratchpad, `pagestub/stub.py`, to look at the page); no
  mention of any AI assistant anywhere; they/them for the owner.

## Approaches considered

How to lay it out (chosen by the owner from mockups at 1920 x 1080, 2560 x 1440
and 3440 x 1440):

- **A. One wide page**, three columns, everything on one page: about 1.4
  screens at 1080p, fits at 1440p.
- **B. Tabs** (chosen): the Effects tab holds every slider in four columns, about
  one screen at 1080p; set-once things move to their own tabs.
- **C. Side menu**: one long wide page with a jump menu: about 1.7 screens at
  1080p.

The owner picked B because the page is used by alt-tabbing out to adjust
sliders, and B puts all of them on one screen even at 1080p.

How to build it:

- **Rework the existing page in place** (chosen). Keeps every tested behaviour
  and the app's endpoints; the change is layout, wording and the A/B fold.
- A fresh page from scratch: would re-earn the same fixes for the same result.
- A framework: adds a build step and outside code for nothing the owner sees.

## The design

### The top bar (on every tab)

Left to right: **SC Shaker**; a connection sentence; the setup chip; the
update cluster; **Report a bug**; **Mute**.

- Connection sentence: "Connected to Star Citizen, flying the *ship*" while a
  stream is open and a vehicle is known; "Connected to Star Citizen" without a
  vehicle; "Waiting for Star Citizen" while not connected; "Replaying
  *recording name*" during a replay. The ship name is the game's id made
  readable (builder's call on the rule, for example drop the maker's prefix and
  turn underscores into spaces: `ANVL_Hornet_F7CM_Mk2` to "Hornet F7CM Mk2").
- Setup chip, from today's `/api/checks` items:
  - any item failing: red "1 setup problem" / "N setup problems", and a red
    banner under the bar on every tab listing each failing item's title, its
    detail and its fix button (the same fixes as today: Download D-BOX
    HaptiSync Center, Set up connector, Choose a sound card);
  - no failure but a warning: the warning's title in amber (for example "Star
    Citizen is not connected");
  - all fine: green "Setup looks good".
  Clicking the chip opens the App tab at the setup checks.
- Update cluster: as today, but in the bar. With an update: "Version X is
  ready", **Update now**, **What's new** (the release notes link). Without:
  "SC Shaker X is up to date" and **Check for updates**. While checking or
  applying, the same messages as today. The button keeps the id
  `updates-now`.
- **Report a bug** (was "Copy report"): does what Copy report does today (fetch
  `/api/report`, copy it, show the text if copying fails) and then says
  "Copied your setup details. Paste them into a new issue on GitHub:" with the
  link to the issue form. The note sits under the bar and stays until the next
  click elsewhere or 20 s.
- **Mute** / **Unmute**: as today.

### Tabs

- Four tabs as an accessible tab list (arrow keys move between tabs).
- The last tab used is remembered in the browser (`localStorage`); the first
  visit opens Effects.
- Polling, the trace and the activity lines run as today. The trace draws only
  while the Effects tab is shown.

### Effects tab

The live signal trace (label "Live signal to the shaker"; the limiter warning
as today), then four columns:

1. **Weapons and hits** (subtitle "In a ship."). Options line: **Bigger hits
   feel deeper** (on/off), **Incoming hits cut through** (on/off). Rows: Ship
   guns, Missile launches, Explosions, Collisions, Incoming hits, Turret
   turning.
2. **Flight** (subtitle "In a ship. These are steady hums."). Options line:
   **Keep at most** [Off, 1 to 6] **hums at once**, and a link **Which ones
   win** that opens the priority list (below). Rows: G-force (with **Drops the
   tone** on/off), Turning (with **Flutter / Steady**), Thrust (with **Smooth /
   Rough**), Speed, VTOL thrusters, Quantum travel, Jump points.
3. **Ship systems** (subtitle "In a ship."): Engine idle, Power up and down,
   Landing gear, Seats and flight mode. Under it, **Mix** ("How everything plays
   together."): Overall strength, Hits push the hum down, Your guns push the
   hum down.
4. **On foot and EVA** ("Your own weapons, steps and suit thrusters."): Your
   weapons, Footsteps, Jump landings, Suit thrusters, Heartbeat (with **Starts
   at** [bpm] under its name).

Each effect row, compact: the name (with its option control under it where it
has one), the slider, the value, **On/Off**, **Test**, and today's activity line
under the slider. The hint (the table below) is the row's tooltip and the
slider's accessible description; it is not shown as a second line, so the tab
fits one screen. The rows lose today's **▲ ▼** buttons and drag handles.

The columns wrap on narrower windows (at about 1280 px, two columns; very
narrow, one), never scroll sideways.

**Which ones win**: a short panel inside Flight, closed by default. "When more
hums play than you allow, the ones higher in this list win, unless a lower one
is much stronger. Drag to reorder, or use the arrows." It lists the ship hums
(G-force, Turning, Thrust, VTOL thrusters, Turret turning, Quantum travel, Jump
points, Speed, Engine idle) in the saved order, with drag and **▲ ▼**, and
saves the order as today (`change({order: {ship: [...]}})`, with the 900 ms hold
against snapping back). The saved list keeps every ship effect: the hums in
the chosen order, then the other ship effects in their current relative order.
On foot there is one hum (Suit thrusters), so no list there.

### Shaker setup tab

- **Sound card** ("The output your shaker's amplifier is plugged into."): the
  device picker, **Send to** Both channels / Left / Right, **Look for sound
  cards again**, and the "Playing to ... at 48 kHz" line as small text.
- **Tune to your seat** ("Find where your seat shakes best: play the tone,
  slide it, and mark three points. Effects are kept between the lowest and
  highest."): the band strip with its draggable marks, the tone controls (Play
  tone, Steady / Pulsed, Sweep the range, -1 Hz, +1 Hz), then three numbered
  steps, each with its value, one line of help and a **Set as ...** button:
  1. Lowest: "Where knocking stops at the bottom."
  2. Strongest: "Where the seat shakes hardest. Effects are pitched around it."
  3. Highest: "Where the shake turns into a buzz you can hear."
  Then **Tone volume** ("Start low."). The exact frequency sliders that are
  under the strip today stay, beside or under the steps (builder's call).

### Recordings tab

"Record what the game sends while you fly, then play it back here to adjust
the sliders without the game running." **Start recording** / **Stop
recording** with today's size note, then the list: date and time, length, size,
**Play** / **Stop**, **Delete**. Replay position as today.

### App tab

- **App**: "SC Shaker *version*" with **Check for updates**; Check for updates
  every day (on/off); Start with Windows (on/off, shown only where today's page
  shows it); Settings "Your sliders and choices, to keep or move to another PC."
  **Save to a file** / **Load from a file**; "Something wrong?" **Report a
  bug**.
- **Game connection** (was "Received from the game"): connection state and
  updates a second, the ship, the port, and today's list of what the game has
  sent so far (with "Nothing yet. Start the game and get in a ship." when
  empty).
- **Setup checks**: every `/api/checks` item with its state, detail and fix
  button, as the checklist shows them today.

### Wording

New wording for everything that changes. Anything not listed keeps today's
text.

| Where | Today | New |
|---|---|---|
| Bar | Star Citizen connected | Connected to Star Citizen |
| Bar | In ANVL_Hornet_F7CM_Mk2 | flying the Hornet F7CM Mk2 |
| Bar | Version X is available | Version X is ready |
| Bar | Release notes | What's new |
| Bar, App | Check now | Check for updates |
| Bar, App | Copy report | Report a bug |
| Tab | Output, Shaker tuning | Shaker setup |
| Tab | (App and Received from the game) | App |
| Effects | Signal to the shaker, last second | Live signal to the shaker |
| Effects | In a ship (one section) | Weapons and hits, Flight, Ship systems |
| Effects | Each fader sets how strongly ... | (gone: the tooltip on each row says it) |
| Row | Missile launch | Missile launches |
| Row | Impacts | Collisions |
| Row | Hits taken | Incoming hits |
| Row | Maneuvering | Turning |
| Row | Speed hum | Speed |
| Row | VTOL | VTOL thrusters |
| Row | Wormhole | Jump points |
| Row | Power on / off | Power up and down |
| Row | Ship events | Seats and flight mode |
| Row | Hand-held weapons | Your weapons |
| Row | Landings | Jump landings |
| Row | EVA thrusters | Suit thrusters |
| Row | Heartbeat starts at | Starts at (under Heartbeat) |
| Mix | Master | Overall strength |
| Mix | Ducking | Hits push the hum down |
| Mix | Your guns dip the hums | Your guns push the hum down |
| Setup | Output | Sound card |
| Setup | (no label) Both / Left / Right | Send to: Both channels / Left / Right |
| Setup | Rescan sound cards | Look for sound cards again |
| Setup | Shaker tuning | Tune to your seat |
| Setup | (70-word paragraph) | Find where your seat shakes best: ... |
| Setup | Auto sweep | Sweep the range |
| Setup | Use as lowest / strongest / highest | Set as lowest / strongest / highest |
| Setup | Tone level | Tone volume |
| Recordings | Record session | Start recording |
| Recordings | Replay | Play |
| App | Check for updates daily: On | Check for updates every day |
| App | Start SC Shaker with Windows: Off | Start with Windows |
| App | Export settings / Import settings | Save to a file / Load from a file |
| App | Received from the game | Game connection |
| Tray menu | Copy report for a bug report | Report a bug (copies your setup details) |

Hints for the rows (the tooltip), saying what you feel:

| Row | Hint |
|---|---|
| Ship guns | A kick for each shot from your ship's guns. |
| Missile launches | A clunk as the missile drops, then the rush of it leaving. |
| Explosions | A deep boom when a missile or a ship blows up near you. |
| Collisions | A heavy thump when your ship hits something. |
| Incoming hits | A dull thud each time your ship is shot. |
| Turret turning | A motor hum that follows how fast you turn a turret. |
| G-force | A heavy rumble while hard turns and burns press you into the seat. |
| Turning | A tone while the ship rotates quickly: steady, or a 7 Hz flutter. |
| Thrust | Rumble that follows how hard the engines push. |
| Speed | A low hum that rises with speed. |
| VTOL thrusters | A motor whir while the engines swing for VTOL, and a clunk as they lock. |
| Quantum travel | The drive winding up, a hum for the jump, and a thump as you drop out. |
| Jump points | The pull at a jump point and the buffeting inside the tunnel. |
| Engine idle | A low, steady hum while the ship is powered. |
| Power up and down | A rising rumble as the ship powers up, a falling one as it shuts down. |
| Landing gear | A clunk as the gear starts and as it locks. |
| Seats and flight mode | A clunk when you take or leave a seat, or switch decoupled mode. |
| Your weapons | A kick for each shot, sized by the recoil. |
| Footsteps | A light tap for each step. |
| Jump landings | A thump when you land after a jump or a fall, harder the further you fell. |
| Suit thrusters | A soft rumble while your suit's thrusters push. |
| Heartbeat | Your character's pulse once it climbs past Starts at. Zero plays it always. |
| Overall strength | How strongly everything reaches the shaker. |
| Hits push the hum down | How far a hit, an explosion or a collision pushes the steady hums down so it stands out. |
| Your guns push the hum down | How far your own guns push the steady hums down. 0 leaves them alone. |
| Bigger hits feel deeper | Hits, explosions and collisions sound deeper the harder they are. |
| Incoming hits cut through | Your gun kicks step back while you are being hit. |
| Drops the tone | Pulling G slides the whole rumble down. |
| Keep at most | Only the most important steady hums play when many would at once. |

### Settings and engine: the A/B results

| Switch | Result | Becomes |
|---|---|---|
| Hit rumble | B removed | the rumble code goes (`ship.py` rumble path, the `rumble` level and its pitch, `RUMBLE_*`, `_FADER`, the rumble's hold on cut-through) |
| Calmer sustained fire | B removed | the calm-fire code goes (`telemetry.py` `CALM_*`, `_burst_start` use for it) |
| Bigger feels deeper | kept | setting `size_pitch`, default **on** |
| G-force drops the tone | kept | setting `g_drop`, default **on** |
| Steady maneuvering | kept | setting `steady_maneuver`, default **on** (Steady); off is Flutter |
| Rough thrust | kept | setting `rough_thrust`, default **on** (Rough); off is Smooth |
| Incoming hits cut through | kept | setting `cut_through`, default **off** |
| Steady ducking | B wins, no option | always on; today's A ducking path goes; the crash rule (a crash that ends the flight silences the ship hums) always applies |
| Fewer things at once | untested, kept | setting `hum_cap`: 0 means off (the default), 1 to 6 the limit |
| Your guns dip the hums | kept | setting `gun_ducking`, 0 to 1, default **0** |

- The new keys are top-level booleans in `shaker.json`, validated like the
  others. `feel_b` and the `FEEL` table go; `App.feel_meta` and `GET
  /api/feel` go.
- Loading a settings file that still has `feel_b` (the 0.3.0.1 test build):
  the five booleans and `hum_cap` take the new defaults (owner's call), whatever
  the test switches were; `feel_b` is dropped. Every slider level, the band,
  `ducking`, `gun_ducking` and `order` are kept. A 0.3.0 file (no `feel_b`) gets
  the defaults for the new keys.
- The engine reads the new settings each block where it read `self._b(...)`.
  With all five booleans and `gun_ducking` and `hum_cap` at their defaults, the
  sound is today's sound with those B switches on (the A/B box's B path),
  except the two removed behaviours.
- `DEFAULT_ORDER["ship"]` drops nothing (every ship effect keeps a place);
  `hit_taken` no longer stands in for a rumble in the cap.

### Docs and release

- `docs/SHAKER.md`: the control page sections rewritten for the tabs; the A/B
  section replaced by the options as they now are.
- The two README screenshots (`docs/control-page.png`,
  `docs/control-page-live.png`) retaken from the stand-in page server, with
  their alt text updated.
- Version 0.4.0, with release notes in `docs/releases/`. Whether and when to
  release is the owner's call; nothing is pushed or tagged without asking.

## Acceptance

- On a 1920 x 1080 screen, in a full-size Edge or Chrome window, the Effects tab
  shows the bar, the trace and all four columns without scrolling (checked on
  the stand-in page server at a 1920 x 930 viewport).
- At 1280 px wide nothing scrolls sideways.
- A failing setup check shows its banner on each of the four tabs.
- Dragging any slider never snaps back; the priority list's order saves and
  stays; the update line does not rebuild on each poll (today's tests keep
  passing or are carried over).
- Loading a 0.3.0 settings file and a 0.3.0.1 file keeps every slider level and
  gives the new keys their defaults.
- No string from the "Today" column of the wording table is left on the page,
  except where it is also the "New" text.
- The full test suite passes; the page script parses.

## Left to the builder

- CSS sizes, spacing, breakpoints, and how the columns stack, within the fit
  requirement.
- How the tooltip is shown (title attribute, a custom tooltip, or both), as
  long as keyboard focus also reveals the hint.
- How the script inside the page is organised.
- The ship-name cleanup rule.
- Where the exact frequency sliders sit on the Shaker setup tab.
- Test names and how the page tests are split.
