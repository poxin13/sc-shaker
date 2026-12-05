# A floor of their own for the steady hums

Date: 2026-12-05. Goes into 0.4.0 before it is released. Approved by the owner.

## Why

Every effect is kept between Lowest frequency and Highest frequency. On the
owner's seat (measured with a phone and confirmed by feel) the seat answers
firmly from about 27 Hz and peaks at 29 Hz, while 22 to 25 Hz is felt only
faintly, as something deep. With Lowest at 27 Hz the steady hums (G-force,
thrust, turning and the others, which often sit on the floor) are strong, but
the deep tail of explosions and collisions is cut off. With Lowest at 25 Hz
the booms get their depth back but the hums sit where the seat barely moves.
Every rig is different, so nothing may be decided for other users.

## Design

- New setting `hum_low` (Hz), shown as **Steady hums start at**. The steady
  hums (every continuous level: thrust, speed, maneuver, gforce, idle,
  quantum, wormhole, vtol, turret, eva) never play below it; one-off thuds
  (every hit) still go down to Lowest frequency.
- Stored value 0 means "same as Lowest frequency", the default, so anyone who
  never touches it hears exactly 0.4.0 without it. A value takes effect
  clamped to between Lowest frequency and Strongest frequency (it can never
  push the hums above the seat's strongest point, and never below Lowest).
  Stored range 0 to 120, like the other frequencies.
- Engine: the shared tone (and rough thrust's wander) is held between the
  effective hum floor and Highest; hits keep using Lowest and Highest.
- Shaker setup, Tune to your seat: a fourth numbered step, between Lowest and
  Strongest:
  1. Lowest: "Where knocking stops at the bottom."
  2. **Steady hums start at: "Where the seat still answers firmly. G-force,
     thrust and the other steady hums stay at or above it."** with a
     **Set as hums start** button and its exact slider, like the others.
  3. Strongest. 4. Highest.
  The band strip shows it as a fourth mark (draggable, keyboard-movable, like
  the others). While it follows Lowest, the step and the mark show Lowest's
  value.
- Docs (`docs/SHAKER.md` tuning section) and the 0.4.0 release notes say what
  it is for and how to find it with the tone.

## Not changed

Defaults, every other setting, the effects' own pitches. Other rigs get no
new behaviour unless they set it.

## Approaches considered

- **A. Two floors, the new one a setting (chosen):** per rig, found by feel
  with the tone like the other points; default changes nothing.
- B. Automatic (hums never below Strongest minus 2 Hz): no new control, but it
  would change the sound on every rig from an untested rule.
