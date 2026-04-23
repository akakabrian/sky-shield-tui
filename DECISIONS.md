# missile-command-tui — Design Decisions

Clean-room terminal port of Atari's 1980 arcade classic **Missile
Command** (Dave Theurer / Atari). Records the judgment calls made
during construction so future readers understand why this diverges
from the simcity-tui / space-invaders-tui / 2048-tui reference
layouts.

## 1. Licensing — clean-room reimplementation, no vendored assets

Missile Command is Atari IP. The ROM has never been open-sourced.
We do not vendor any commercial assets (sprite sheets, ROM dumps,
wave data, audio) from the original arcade PCB or any subsequent
port.

**Approach:** clean-room reconstruction from publicly documented
design — arcade service manuals, Computer Archeology's annotated
disassembly, the 1981 Atari operator's manual, MAME source-level
notes, and third-party technical write-ups. All consulted as
*design reference, not code*. The game loop, ICBM trajectories,
ABM flight model, explosion radius, cascading chain-reactions,
MIRV split behavior, and wave/difficulty curves are **re-derived**
— we make a game in the *shape* of Missile Command the way
space-invaders-tui is in the shape of Space Invaders.

Where the original design has become cultural shorthand (6 cities,
3 ABM bases, crosshair cursor, expanding-radius blasts, cascading
chains), we keep the beats because they're the iconic reference,
but the implementation — every character in this repo — is our
own.

**Consequence:** no `vendor/` binary. `make bootstrap` is a no-op
with a note. License: MIT. A `NOTICE` file credits Dave Theurer
and Atari as the source of the design inspiration.

## 2. Engine model — native Python, tick-driven (Skill binding-strategy pattern 4)

No SWIG, no subprocess, no external engine. The rules are small
(≤ 20 active ICBMs, ≤ 20 active ABMs, ≤ 20 active explosions, 6
cities, 3 bases) and a pure Python implementation keeps snapshots,
determinism, and QA trivial. This follows the tui-game-build
skill's §2 binding-strategy pattern 4 — "Upstream is SDL-coupled,
asset-locked, or IP-restricted → clean-room Python reimplementation".

**Core loop:** `Engine.tick()` advances one simulation step. The
base tick rate is 50 ms (20 Hz). Each tick steps every missile,
explosion, and MIRV split by its per-tick dx/dy; collisions and
cascade detonations are resolved at the end of the step.

## 3. Playfield — 80×30, 6 cities + 3 ABM bases

Classic Atari layout:

- Playfield 80 cells wide × 30 tall.
- 6 cities in fixed x-slots along the "ground" row (y = 28).
  City slots spaced evenly across the middle 80% of the width;
  3 cities to the left of center, 3 to the right. Each occupies a
  single x column (drawn 3-wide with `├█┤` style glyphs for
  readability; collision tests the centre column).
- 3 ABM (anti-ballistic-missile) bases at:
    - Left corner (x = 3, y = 28)
    - Centre (x = 40, y = 28)
    - Right corner (x = 76, y = 28)
- Each base starts a wave with 10 ABMs of ammo. **Unlike** the
  arcade (which gave all three bases 10 each for a total of 30),
  we keep parity — bases deplete independently and firing always
  uses the *nearest ammo-ed base* to the crosshair.

## 4. ICBMs — trajectories, speed, MIRV splits

**Spawn:** at a random x along the top edge (y = 0), every wave
has a set count of ICBMs (`10 + 2×wave`, capped at 24). Each ICBM
picks a **random target** — either one of the surviving cities or
one of the ammo-ed bases. The trajectory is a straight line from
spawn to target.

**Speed:** per-tick velocity scales with wave number. Base speed
is 0.30 cells/tick, +0.08 per wave. So wave 1 is ~15 s top→bottom,
wave 5 is ~5 s. We store `x,y` as floats and render to the nearest
cell.

**Trail:** each ICBM leaves a visible one-cell-wide line trail.
This is core to the feel of the original.

**MIRV bombs (wave 3+):** on waves ≥ 3, 20% of ICBMs are "MIRV"
and split into 2 or 3 warheads mid-flight at a random altitude
between y=8 and y=14. On split, the parent vanishes; each warhead
gets a new (possibly different) target and a slightly faster
speed (×1.15).

**Smart bombs (wave 5+):** on waves ≥ 5, 10% of ICBMs are "smart"
— they detect nearby explosions and adjust their heading ±1 cell
per tick away from the blast centre. Simplified vs arcade (which
had real dodge AI) but captures the "they evade" feel.

## 5. ABMs — flight, explosion, cascade

**Launch:** on player fire, the *nearest ammo-ed base* to the
crosshair launches one ABM. If no base has ammo, a dry-click
sound plays.

**Flight:** ABM flies from its base to the crosshair position as
an accelerating dot. Accel model: constant velocity of 1.8
cells/tick (4× faster than ICBMs at wave 1 — player must get to
stay ahead). Linear interpolation along the target vector.

**Explosion:** on arrival at the target cell, the ABM detonates
and spawns an `Explosion`. The explosion has a current radius
that grows from 0 to `MAX_RADIUS=4` over 10 ticks, then shrinks
back to 0 over another 10 ticks (20-tick lifetime). During the
*growth phase*, any ICBM or warhead inside the radius is destroyed
(awards 25 points base, ×wave multiplier). Destroyed ICBMs
**spawn a new explosion at their position** → cascading chain
reactions. This is THE core mechanic of Missile Command.

**Shape:** drawn as a filled ring glyph — ~∘◌◍◉ cycled by radius,
dotted outline to give it a "plasma" feel instead of a hard disk.

## 6. Player input — crosshair cursor + fire

**Cursor:** arrow-keys move the crosshair by 1 cell at a time;
**mouse** clicks set the crosshair to the click location AND fire.
Space / `f` fires at the current crosshair position.

**Crosshair:** drawn as `+` with faint `·` ticks at N/S/E/W
positions, in bright yellow. Follows the iconic Atari trackball
crosshair.

**Fire logic:** fire → find nearest ammo-ed base → decrement
ammo → spawn `Abm(origin=base, target=crosshair)`. If all bases
are dry, flash "out of ammo" in the log and play deny sound.

## 7. Wave end + scoring

**Wave ends** when no ICBMs / warheads / smart-bombs remain in
flight AND no explosions are active.

**Bonuses (arcade formula):**
- 25 points × wave × (cities remaining) at wave end
- 5 points × wave × (ammo remaining across all bases) at wave end

**Between waves:** 2-second pause, then `_start_next_wave()`
replenishes all bases to 10 ammo, clears the field, and bumps
the difficulty constants.

## 8. Game over

All 6 cities destroyed. Surviving ABM ammo is irrelevant —
there's no point in an empty city left to defend. Shows a
GameOverScreen with final score, wave reached, and the classic
"The End" message (arcade-accurate).

## 9. Keyboard + mouse bindings

| key | action |
|---|---|
| ← → ↑ ↓ | move crosshair |
| h j k l | move crosshair (vim) |
| space / f | fire |
| mouse click | move crosshair and fire |
| p / escape | pause |
| n | new game (at GAME OVER) |
| s | toggle sound |
| ? | help overlay |
| q | quit |

Arrow keys are `priority=True` on the App so they don't get eaten
by modal screens. Pause / help modals dismiss on any key;
game-over modal has explicit `n` = new game, `q` = quit.

## 10. Persistence

Stored in `$XDG_DATA_HOME/missile-command-tui/state.json`:

    {
      "high_score": 123450,
      "sound_enabled": false
    }

High score is global. No in-progress save — arcade games don't
pause across sessions.

## 11. Stage-7 phases implemented vs skipped

Following the `tui-game-build` skill's phased polish. For
missile-command-tui we landed:

* **Phase A (UI beauty)** — distinct colours per entity type, ICBM
  trails in dim red, explosions in bright yellow→orange gradient,
  cities in cyan with silhouettes, crosshair in pulsing yellow,
  bases drawn as `▙█▟`, starfield background (~0.3% density
  prime-hash pattern).
* **Phase D (sound)** — synth tones for fire / explode /
  city-destroyed / wave-clear / game-over, off by default
  (`s` toggles; `MISSILE_CMD_SOUND=1` pre-enables). Debounce at
  80 ms.
* **Phase E (save/load + stats)** — high-score persistence,
  HelpOverlay, PauseScreen, GameOverScreen modals.
* **Phase F (animation)** — 6 Hz frame counter drives explosion
  ring-glyph swap, crosshair blink, city flame pulse.

Skipped with rationale:

* **Phase B (budget / graphs / overlays)** — no sim state worth
  graphing in an arcade shooter. Score / wave / cities / ammo
  are on a single right-rail panel.
* **Phase C (agent REST API)** — action space is trivial (move
  crosshair by dx/dy + fire). If we ever bot it, the engine is
  importable directly. Left as an open future exercise.
* **Phase G (LLM advisor)** — reactive twitch shooter doesn't
  benefit from Claude-in-the-loop.

## 12. Reference layout match

Package name `missile_command_tui`. Files modeled on
space-invaders-tui's tick-driven engine + 2048-tui's app / tiles /
screens / sounds split. Tests: `qa.py` with Pilot scenarios,
`perf.py` with bench targets. Sibling projects in
`~/AI/projects/tui-games/` share the layout exactly.
