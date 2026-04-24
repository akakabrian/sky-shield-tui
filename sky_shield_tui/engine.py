"""Missile Command engine — pure Python, tick-driven.

Modeled on space-invaders-tui's ``Engine``: a fixed tick, a pub/sub
event bus, and all game logic in ``tick()``. See DECISIONS.md.

Coordinates are (x, y) floats with y growing downward. The playfield
is ``FIELD_W`` columns wide by ``FIELD_H`` rows tall. Cities occupy
fixed x-slots at y=``GROUND_Y``; ABM bases at the corners and centre.
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass, field
from typing import Any, Callable


# ---- field dimensions --------------------------------------------------

FIELD_W = 80
FIELD_H = 30
GROUND_Y = 28          # row where cities + bases sit; y >= GROUND_Y is "buried"

# ---- cities + bases ----------------------------------------------------

# 6 cities spaced evenly across the middle 80% of the field, 3 either side
# of centre.  Slot x positions carefully chosen to leave room for bases at
# the corners.
CITY_SLOTS: tuple[int, ...] = (12, 22, 32, 48, 58, 68)
BASE_SLOTS: tuple[int, ...] = (3, 40, 76)
AMMO_PER_WAVE = 10

# ---- ICBM spawning / speed --------------------------------------------

ICBM_BASE_SPEED = 0.30       # cells per tick at wave 1
ICBM_SPEED_STEP = 0.08       # extra cells/tick per wave
ICBM_COUNT_BASE = 10
ICBM_COUNT_STEP = 2
ICBM_COUNT_CAP = 24

# MIRV / smart-bomb difficulty gates
MIRV_WAVE = 3
MIRV_FRACTION = 0.20
MIRV_SPLIT_MIN_Y = 8
MIRV_SPLIT_MAX_Y = 14
MIRV_SPEED_BOOST = 1.15

SMART_WAVE = 5
SMART_FRACTION = 0.10
SMART_DODGE_RADIUS = 6

# ---- ABM --------------------------------------------------------------

ABM_SPEED = 1.8              # cells per tick — several× faster than ICBMs
EXPLOSION_MAX_RADIUS = 4
EXPLOSION_GROW_TICKS = 10    # ticks to reach MAX_RADIUS
EXPLOSION_FADE_TICKS = 10    # ticks to fade back to 0
EXPLOSION_LIFETIME = EXPLOSION_GROW_TICKS + EXPLOSION_FADE_TICKS

# ---- scoring ----------------------------------------------------------

POINTS_ICBM_KILL = 25
POINTS_CITY_BONUS = 25       # × wave × cities remaining
POINTS_AMMO_BONUS = 5        # × wave × ammo remaining


# ---- dataclasses --------------------------------------------------------


@dataclass
class City:
    slot: int      # index into CITY_SLOTS
    x: int
    alive: bool = True


@dataclass
class Base:
    slot: int      # index into BASE_SLOTS
    x: int
    ammo: int = AMMO_PER_WAVE
    destroyed: bool = False


@dataclass
class Icbm:
    """An in-flight ICBM (or MIRV warhead).

    Position (x, y) are floats; dx, dy are per-tick velocity components.
    ``trail`` stores integer-cell points traversed so far, for rendering.
    """
    x: float
    y: float
    dx: float
    dy: float
    target_x: int
    target_y: int
    kind: str = "icbm"        # "icbm" | "mirv" | "warhead" | "smart"
    split_y: float = 0.0      # y at which a MIRV splits (0 = never)
    trail: list[tuple[int, int]] = field(default_factory=list)
    alive: bool = True

    def cell(self) -> tuple[int, int]:
        return int(round(self.x)), int(round(self.y))


@dataclass
class Abm:
    """Anti-ballistic missile in flight from base to target."""
    x: float
    y: float
    dx: float
    dy: float
    target_x: int
    target_y: int
    origin_base: int
    trail: list[tuple[int, int]] = field(default_factory=list)
    alive: bool = True

    def cell(self) -> tuple[int, int]:
        return int(round(self.x)), int(round(self.y))


@dataclass
class Explosion:
    """Expanding + fading blast at (x, y)."""
    x: int
    y: int
    age: int = 0
    wave: int = 1         # wave at creation — for point-multiplier on cascades

    def radius(self) -> float:
        """Current radius — grows over GROW_TICKS then fades over FADE_TICKS."""
        if self.age < EXPLOSION_GROW_TICKS:
            return (self.age / EXPLOSION_GROW_TICKS) * EXPLOSION_MAX_RADIUS
        fade = self.age - EXPLOSION_GROW_TICKS
        if fade < EXPLOSION_FADE_TICKS:
            return (1.0 - fade / EXPLOSION_FADE_TICKS) * EXPLOSION_MAX_RADIUS
        return 0.0

    @property
    def dead(self) -> bool:
        return self.age >= EXPLOSION_LIFETIME


# ---- notification channel ----------------------------------------------


@dataclass
class Notification:
    kind: str
    text: str


# ---- engine ------------------------------------------------------------


class Engine:
    """Missile Command game state + tick loop.

    Events:
      * 'tick' ()
      * 'fire_abm' (Abm)
      * 'fire_dry' ()                   player fired with no ammo
      * 'icbm_spawned' (Icbm)
      * 'icbm_killed' (Icbm)            by an ABM/cascade
      * 'icbm_hit_ground' (Icbm, kind)  a ground entity was destroyed
      * 'explosion' (Explosion)
      * 'city_destroyed' (City)
      * 'base_destroyed' (Base)
      * 'mirv_split' (Icbm, warheads)
      * 'wave_clear' (wave_no)
      * 'game_over' (reason)
      * 'notify' (Notification)
    """

    def __init__(self, seed: int | None = None) -> None:
        self.rng = random.Random(seed)
        self.tick_count = 0

        # Score / wave
        self.score = 0
        self.high_score = 0
        self.wave = 1

        # Terminal flags
        self.game_over = False
        self.game_over_reason: str | None = None
        self.paused = False

        # Crosshair
        self.cursor_x = FIELD_W // 2
        self.cursor_y = FIELD_H // 2

        # Entities
        self.cities: list[City] = [City(i, x) for i, x in enumerate(CITY_SLOTS)]
        self.bases: list[Base] = [Base(i, x) for i, x in enumerate(BASE_SLOTS)]
        self.icbms: list[Icbm] = []
        self.abms: list[Abm] = []
        self.explosions: list[Explosion] = []

        # Wave state
        self._wave_icbms_to_spawn = 0
        self._wave_spawn_cooldown = 0
        self._wave_end_cooldown = 0   # ticks after wave clear before next wave
        self._between_waves = False

        # Pub/sub
        self._subs: dict[str, list[Callable[..., None]]] = {}
        self.log: list[Notification] = []

        # Kick off wave 1 immediately.
        self._begin_wave(1)

    # --- pub/sub --------------------------------------------------------

    def on(self, event: str, cb: Callable[..., None]) -> None:
        self._subs.setdefault(event, []).append(cb)

    def emit(self, event: str, *args: Any, **kwargs: Any) -> None:
        for cb in list(self._subs.get(event, ())):
            cb(*args, **kwargs)

    def notify(self, kind: str, text: str) -> None:
        n = Notification(kind, text)
        self.log.append(n)
        if len(self.log) > 200:
            del self.log[:50]
        self.emit("notify", n)

    # --- wave control ---------------------------------------------------

    def _icbm_speed(self) -> float:
        return ICBM_BASE_SPEED + (self.wave - 1) * ICBM_SPEED_STEP

    def _icbm_count_for_wave(self) -> int:
        return min(ICBM_COUNT_CAP,
                   ICBM_COUNT_BASE + (self.wave - 1) * ICBM_COUNT_STEP)

    def _begin_wave(self, wave: int) -> None:
        self.wave = wave
        # Restock ammo in all surviving bases.
        for b in self.bases:
            if not b.destroyed:
                b.ammo = AMMO_PER_WAVE
        self._wave_icbms_to_spawn = self._icbm_count_for_wave()
        self._wave_spawn_cooldown = 10
        self._between_waves = False
        self._wave_end_cooldown = 0
        self.notify("wave", f"Wave {wave} — incoming!")
        self.emit("wave_start", wave)

    def _end_wave(self) -> None:
        cities_left = sum(1 for c in self.cities if c.alive)
        ammo_left = sum(b.ammo for b in self.bases if not b.destroyed)
        city_bonus = POINTS_CITY_BONUS * self.wave * cities_left
        ammo_bonus = POINTS_AMMO_BONUS * self.wave * ammo_left
        self.add_score(city_bonus)
        self.add_score(ammo_bonus)
        self.notify("wave_end",
                    f"Wave {self.wave} cleared! Cities: +{city_bonus}, "
                    f"Ammo: +{ammo_bonus}")
        self.emit("wave_clear", self.wave)
        if cities_left == 0:
            self._trigger_game_over("All cities destroyed.")
            return
        self._between_waves = True
        self._wave_end_cooldown = 40  # ~2 s at 50 ms ticks

    # --- spawn ICBMs ----------------------------------------------------

    def _spawn_icbm(self) -> None:
        """Spawn a single ICBM at top with a random target + type."""
        spawn_x = self.rng.randint(2, FIELD_W - 3)
        spawn_y = 0.0

        # Pick a target — alive city or undestroyed base.
        candidates: list[tuple[int, int]] = []
        for c in self.cities:
            if c.alive:
                candidates.append((c.x, GROUND_Y))
        for b in self.bases:
            if not b.destroyed:
                candidates.append((b.x, GROUND_Y))
        if not candidates:
            # No targets left — this shouldn't happen; game would be over.
            return
        tx, ty = self.rng.choice(candidates)

        # Type: default ICBM. Roll for MIRV, then smart-bomb.
        kind = "icbm"
        split_y = 0.0
        speed = self._icbm_speed()
        if self.wave >= MIRV_WAVE and self.rng.random() < MIRV_FRACTION:
            kind = "mirv"
            split_y = self.rng.uniform(MIRV_SPLIT_MIN_Y, MIRV_SPLIT_MAX_Y)
        elif self.wave >= SMART_WAVE and self.rng.random() < SMART_FRACTION:
            kind = "smart"

        # Compute velocity vector.
        dx_total = tx - spawn_x
        dy_total = ty - spawn_y
        dist = math.hypot(dx_total, dy_total) or 1.0
        dx = (dx_total / dist) * speed
        dy = (dy_total / dist) * speed

        icbm = Icbm(
            x=float(spawn_x), y=spawn_y,
            dx=dx, dy=dy,
            target_x=tx, target_y=ty,
            kind=kind,
            split_y=split_y,
        )
        self.icbms.append(icbm)
        self.emit("icbm_spawned", icbm)

    # --- input (player) -------------------------------------------------

    def move_cursor(self, dx: int, dy: int) -> None:
        if self.game_over or self.paused:
            return
        self.cursor_x = max(0, min(FIELD_W - 1, self.cursor_x + dx))
        # Don't let cursor dip into the ground row — it's visually confusing
        # and the player never fires into their own city.
        self.cursor_y = max(0, min(GROUND_Y - 1, self.cursor_y + dy))

    def set_cursor(self, x: int, y: int) -> None:
        if self.game_over or self.paused:
            return
        self.cursor_x = max(0, min(FIELD_W - 1, x))
        self.cursor_y = max(0, min(GROUND_Y - 1, y))

    def fire(self) -> bool:
        """Fire from the nearest ammo-ed base toward the crosshair.

        Returns True if an ABM launched, False if no ammo / can't fire."""
        if self.game_over or self.paused:
            return False
        # Find nearest ammo-ed base by x-distance to cursor.
        best: Base | None = None
        best_d = 10_000
        for b in self.bases:
            if b.destroyed or b.ammo <= 0:
                continue
            d = abs(b.x - self.cursor_x)
            if d < best_d:
                best_d = d
                best = b
        if best is None:
            self.emit("fire_dry")
            self.notify("dry", "Out of ammo!")
            return False
        best.ammo -= 1
        # Compute velocity.
        tx, ty = self.cursor_x, self.cursor_y
        dx_total = tx - best.x
        dy_total = ty - GROUND_Y
        dist = math.hypot(dx_total, dy_total) or 1.0
        dx = (dx_total / dist) * ABM_SPEED
        dy = (dy_total / dist) * ABM_SPEED
        abm = Abm(
            x=float(best.x), y=float(GROUND_Y),
            dx=dx, dy=dy,
            target_x=tx, target_y=ty,
            origin_base=best.slot,
        )
        self.abms.append(abm)
        self.emit("fire_abm", abm)
        return True

    def toggle_pause(self) -> bool:
        if self.game_over:
            return False
        self.paused = not self.paused
        return self.paused

    # --- tick -----------------------------------------------------------

    def tick(self) -> None:
        """Advance one simulation step. Safe to call when paused/over."""
        if self.game_over or self.paused:
            return
        self.tick_count += 1

        if self._between_waves:
            self._wave_end_cooldown -= 1
            if self._wave_end_cooldown <= 0:
                self._begin_wave(self.wave + 1)
            self.emit("tick")
            return

        self._step_spawn()
        self._step_icbms()
        self._step_abms()
        self._step_explosions()
        self._resolve_collisions()
        self._check_wave_end()
        self._check_game_over()

        self.emit("tick")

    # --- spawn cadence --------------------------------------------------

    def _step_spawn(self) -> None:
        if self._wave_icbms_to_spawn <= 0:
            return
        self._wave_spawn_cooldown -= 1
        if self._wave_spawn_cooldown > 0:
            return
        self._spawn_icbm()
        self._wave_icbms_to_spawn -= 1
        # Next spawn in 6-30 ticks. Higher waves pack them tighter.
        base = max(4, 30 - self.wave * 3)
        self._wave_spawn_cooldown = self.rng.randint(max(3, base // 2), base)

    # --- ICBM step + MIRV + smart -------------------------------------

    def _step_icbms(self) -> None:
        # Snapshot the list — _mirv_split appends warheads, and we don't
        # want to step them on the tick they're born (CPython iterates by
        # index, so a live list would feed newly-appended warheads into
        # the same loop).
        for icbm in list(self.icbms):
            if not icbm.alive:
                continue
            # Smart bomb: adjust heading away from nearby explosions.
            if icbm.kind == "smart":
                self._smart_dodge(icbm)
            # Advance position.
            icbm.x += icbm.dx
            icbm.y += icbm.dy
            # Record trail cell.
            cell = icbm.cell()
            if not icbm.trail or icbm.trail[-1] != cell:
                icbm.trail.append(cell)
                if len(icbm.trail) > 40:
                    del icbm.trail[:10]
            # MIRV split check.
            if icbm.kind == "mirv" and icbm.y >= icbm.split_y:
                self._mirv_split(icbm)
                continue

    def _smart_dodge(self, icbm: Icbm) -> None:
        """If an explosion is within SMART_DODGE_RADIUS, veer sideways."""
        for ex in self.explosions:
            if ex.radius() < 0.5:
                continue
            dx = icbm.x - ex.x
            dy = icbm.y - ex.y
            if math.hypot(dx, dy) < SMART_DODGE_RADIUS:
                # Nudge dx away from explosion — don't change dy, so it
                # still falls.
                sign = 1 if dx >= 0 else -1
                icbm.dx += sign * 0.12
                # Keep total speed sane.
                speed = self._icbm_speed() * 1.2
                mag = math.hypot(icbm.dx, icbm.dy) or 1.0
                icbm.dx = (icbm.dx / mag) * speed
                icbm.dy = (icbm.dy / mag) * speed
                return

    def _mirv_split(self, parent: Icbm) -> None:
        """Replace a MIRV ICBM with 2-3 warheads on fresh trajectories."""
        parent.alive = False
        n = self.rng.choice((2, 3))
        warheads: list[Icbm] = []
        speed = self._icbm_speed() * MIRV_SPEED_BOOST
        for _ in range(n):
            # Pick a fresh random target.
            candidates: list[tuple[int, int]] = []
            for c in self.cities:
                if c.alive:
                    candidates.append((c.x, GROUND_Y))
            for b in self.bases:
                if not b.destroyed:
                    candidates.append((b.x, GROUND_Y))
            if not candidates:
                break
            tx, ty = self.rng.choice(candidates)
            dx_total = tx - parent.x
            dy_total = ty - parent.y
            dist = math.hypot(dx_total, dy_total) or 1.0
            dx = (dx_total / dist) * speed
            dy = (dy_total / dist) * speed
            wh = Icbm(
                x=parent.x, y=parent.y,
                dx=dx, dy=dy,
                target_x=tx, target_y=ty,
                kind="warhead",
            )
            warheads.append(wh)
        self.icbms.extend(warheads)
        self.emit("mirv_split", parent, warheads)

    # --- ABM step -------------------------------------------------------

    def _step_abms(self) -> None:
        for abm in self.abms:
            if not abm.alive:
                continue
            # Advance position.
            abm.x += abm.dx
            abm.y += abm.dy
            cell = abm.cell()
            if not abm.trail or abm.trail[-1] != cell:
                abm.trail.append(cell)
                if len(abm.trail) > 40:
                    del abm.trail[:10]
            # Reached target? Compare distance-to-target to step length.
            ax, ay = abm.x, abm.y
            dx = abm.target_x - ax
            dy = abm.target_y - ay
            if math.hypot(dx, dy) <= ABM_SPEED:
                # Detonate at target cell.
                abm.alive = False
                self._detonate(abm.target_x, abm.target_y)

    # --- explosion ------------------------------------------------------

    def _detonate(self, x: int, y: int) -> Explosion:
        ex = Explosion(x=int(x), y=int(y), age=0, wave=self.wave)
        self.explosions.append(ex)
        self.emit("explosion", ex)
        return ex

    def _step_explosions(self) -> None:
        for ex in self.explosions:
            ex.age += 1
        self.explosions = [e for e in self.explosions if not e.dead]

    # --- collisions -----------------------------------------------------

    def _resolve_collisions(self) -> None:
        """Resolve: ICBM-inside-explosion kills; ICBM reaches ground kills
        city/base; cascades spawn new explosions at killed ICBMs."""

        # Pass 1: ICBMs caught inside any growing explosion radius.
        for icbm in self.icbms:
            if not icbm.alive:
                continue
            ix, iy = icbm.x, icbm.y
            for ex in self.explosions:
                if ex.age >= EXPLOSION_GROW_TICKS + EXPLOSION_FADE_TICKS // 2:
                    # Past the halfway point of the fade — no longer lethal.
                    continue
                r = ex.radius()
                if r < 0.5:
                    continue
                if math.hypot(ix - ex.x, iy - ex.y) <= r:
                    # Kill the ICBM, cascade a new explosion.
                    icbm.alive = False
                    self.add_score(POINTS_ICBM_KILL * self.wave)
                    self.emit("icbm_killed", icbm)
                    self._detonate(int(round(ix)), int(round(iy)))
                    break

        # Pass 2: ICBMs reaching the ground row destroy whatever's there.
        for icbm in self.icbms:
            if not icbm.alive:
                continue
            if icbm.y >= GROUND_Y:
                self._ground_impact(icbm)

        # Drop dead ICBMs and ABMs — rendering picks up the explosion anyway.
        self.icbms = [i for i in self.icbms if i.alive]
        self.abms = [a for a in self.abms if a.alive]

    def _ground_impact(self, icbm: Icbm) -> None:
        """An ICBM reached y >= GROUND_Y. Destroy what's at its x column."""
        icbm.alive = False
        # Always spawn an explosion at the impact point — but only for
        # visual/cascade effect; the target entity is destroyed regardless.
        self._detonate(int(round(icbm.x)), GROUND_Y)
        # Which entity? Check cities first, then bases. Match by x ± 1.
        impact_x = int(round(icbm.x))
        for c in self.cities:
            if c.alive and abs(c.x - impact_x) <= 1:
                c.alive = False
                self.emit("city_destroyed", c)
                self.emit("icbm_hit_ground", icbm, "city")
                self.notify("city_lost", f"City at x={c.x} destroyed!")
                return
        for b in self.bases:
            if not b.destroyed and abs(b.x - impact_x) <= 1:
                b.destroyed = True
                b.ammo = 0
                self.emit("base_destroyed", b)
                self.emit("icbm_hit_ground", icbm, "base")
                self.notify("base_lost", f"Base at x={b.x} destroyed!")
                return
        # No entity hit — just a crater.
        self.emit("icbm_hit_ground", icbm, "ground")

    # --- scoring --------------------------------------------------------

    def add_score(self, pts: int) -> None:
        if pts <= 0:
            return
        self.score += pts
        if self.score > self.high_score:
            self.high_score = self.score

    # --- wave end -------------------------------------------------------

    def _check_wave_end(self) -> None:
        if self._between_waves:
            return
        if self._wave_icbms_to_spawn > 0:
            return
        if self.icbms:
            return
        if self.abms:
            return
        if self.explosions:
            return
        # All clear.
        self._end_wave()

    # --- game over ------------------------------------------------------

    def _check_game_over(self) -> None:
        if self.game_over:
            return
        if not any(c.alive for c in self.cities):
            self._trigger_game_over("All cities destroyed.")

    def _trigger_game_over(self, reason: str) -> None:
        self.game_over = True
        self.game_over_reason = reason
        self.notify("game_over", reason)
        self.emit("game_over", reason)

    def restart(self) -> None:
        """Reset for a new game. Keeps high_score across runs."""
        high = self.high_score
        self.__init__(seed=None)
        self.high_score = high

    # --- state snapshot -------------------------------------------------

    def snapshot(self) -> dict[str, Any]:
        return {
            "tick": self.tick_count,
            "score": self.score,
            "high_score": self.high_score,
            "wave": self.wave,
            "cities_alive": sum(1 for c in self.cities if c.alive),
            "total_cities": len(self.cities),
            "ammo_total": sum(b.ammo for b in self.bases if not b.destroyed),
            "bases_alive": sum(1 for b in self.bases if not b.destroyed),
            "icbms_in_flight": sum(1 for i in self.icbms if i.alive),
            "abms_in_flight": sum(1 for a in self.abms if a.alive),
            "explosions_active": len(self.explosions),
            "cursor": (self.cursor_x, self.cursor_y),
            "game_over": self.game_over,
            "paused": self.paused,
            "between_waves": self._between_waves,
        }
