"""Textual app for missile-command-tui.

Layout: FieldView takes most of the screen; a right-rail StatusPanel
shows score / high score / wave / cities / ammo per base. Flash bar
below the field shows transient messages.

Keys documented in DECISIONS.md §9.
"""
from __future__ import annotations

from typing import Optional

from rich.segment import Segment
from rich.style import Style
from rich.text import Text
from textual import events
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.strip import Strip
from textual.widget import Widget
from textual.widgets import Footer, Header, Static

from textual.message import Message

from . import sprites
from . import state as state_mod
from .engine import (
    FIELD_H,
    FIELD_W,
    GROUND_Y,
    Engine,
)
from .screens import GameOverScreen, HelpScreen, PauseScreen
from .sounds import Sounds


class MouseFire(Message):
    """Posted by FieldView on a mouse click — move crosshair + fire."""

    def __init__(self, x: int, y: int) -> None:
        super().__init__()
        self.x = x
        self.y = y


# ---- field render -------------------------------------------------------


class FieldView(Widget):
    """Renders the missile command playfield.

    Full 80×30 redraw per paint, run-length compressed into Segments.
    Draws layers in z-order: background → stars → ground → cities →
    bases → ICBM trails → ICBMs → ABM trails → ABMs → explosions →
    crosshair.
    """

    def __init__(self, engine: Engine) -> None:
        super().__init__()
        self.engine = engine
        self._frame = 0
        self._blank_cache: dict[int, str] = {}
        self._matrix_cache: Optional[tuple[object, list[list[tuple[str, Style]]]]] = None

    def field_pixel_size(self) -> tuple[int, int]:
        return FIELD_W, FIELD_H

    def _blank(self, n: int) -> str:
        s = self._blank_cache.get(n)
        if s is None:
            s = " " * n
            self._blank_cache[n] = s
        return s

    def _field_background(self, x: int, y: int) -> tuple[str, Style]:
        if sprites.star_at(x, y):
            return sprites.STAR_GLYPH, sprites.STAR_STYLE
        return sprites.FIELD_BG_BLANK, sprites.FIELD_BG

    def _build_field_matrix(self) -> list[list[tuple[str, Style]]]:
        W, H = FIELD_W, FIELD_H
        grid: list[list[tuple[str, Style]]] = [
            [self._field_background(x, y) for x in range(W)]
            for y in range(H)
        ]
        e = self.engine
        frame = self._frame

        # Ground line one row below cities for visual base-plate. We use
        # GROUND_Y+1 which is 29 — still inside the 30-tall grid.
        gy = GROUND_Y + 1
        if 0 <= gy < H:
            for x in range(W):
                grid[gy][x] = (sprites.GROUND_GLYPH, sprites.GROUND_STYLE)

        # Cities
        for c in e.cities:
            if c.alive:
                for dx, glyph in zip((-1, 0, 1), sprites.CITY_SPRITE):
                    fx = c.x + dx
                    if 0 <= fx < W and 0 <= GROUND_Y < H:
                        grid[GROUND_Y][fx] = (glyph, sprites.CITY_STYLE)
            else:
                for dx, glyph in zip((-1, 0, 1), sprites.CITY_DEAD_SPRITE):
                    fx = c.x + dx
                    if 0 <= fx < W and 0 <= GROUND_Y < H:
                        grid[GROUND_Y][fx] = (glyph, sprites.CITY_DEAD_STYLE)

        # Bases
        for b in e.bases:
            if not b.destroyed:
                for dx, glyph in zip((-1, 0, 1), sprites.BASE_SPRITE):
                    fx = b.x + dx
                    if 0 <= fx < W and 0 <= GROUND_Y < H:
                        grid[GROUND_Y][fx] = (glyph, sprites.BASE_STYLE)
                # Ammo ticks — drawn above base centre.
                # Show up to 10 ammo stacked as dots (1 row above, 5 then 5).
                # Compact: one char per 2 ammo, centred.
                if b.ammo > 0:
                    ammo_y = GROUND_Y - 1
                    if 0 <= ammo_y < H:
                        # Show up to 5 dots spanning b.x-2..b.x+2.
                        dots = min(5, (b.ammo + 1) // 2)
                        for k in range(dots):
                            fx = b.x - 2 + k
                            if 0 <= fx < W:
                                grid[ammo_y][fx] = (
                                    sprites.BASE_AMMO_GLYPH,
                                    sprites.BASE_AMMO_STYLE,
                                )
            else:
                for dx, glyph in zip((-1, 0, 1), sprites.BASE_DEAD_SPRITE):
                    fx = b.x + dx
                    if 0 <= fx < W and 0 <= GROUND_Y < H:
                        grid[GROUND_Y][fx] = (glyph, sprites.BASE_DEAD_STYLE)

        # ICBM trails first (so head overwrites)
        for icbm in e.icbms:
            if icbm.kind == "mirv":
                t_style = sprites.MIRV_TRAIL_STYLE
            elif icbm.kind == "warhead":
                t_style = sprites.WARHEAD_TRAIL_STYLE
            elif icbm.kind == "smart":
                t_style = sprites.SMART_TRAIL_STYLE
            else:
                t_style = sprites.ICBM_TRAIL_STYLE
            for tx, ty in icbm.trail[:-1]:
                if 0 <= tx < W and 0 <= ty < H - 1:  # don't overwrite ground
                    # Don't overwrite cities/bases
                    existing = grid[ty][tx]
                    if existing[1] in (sprites.CITY_STYLE, sprites.BASE_STYLE):
                        continue
                    grid[ty][tx] = (sprites.ICBM_TRAIL_GLYPH, t_style)

        # ICBM heads
        for icbm in e.icbms:
            cx, cy = icbm.cell()
            if 0 <= cx < W and 0 <= cy < H:
                if icbm.kind == "mirv":
                    glyph, style = sprites.MIRV_GLYPH, sprites.MIRV_STYLE
                elif icbm.kind == "warhead":
                    glyph, style = sprites.WARHEAD_GLYPH, sprites.WARHEAD_STYLE
                elif icbm.kind == "smart":
                    glyph, style = sprites.SMART_GLYPH, sprites.SMART_STYLE
                else:
                    glyph, style = sprites.ICBM_GLYPH, sprites.ICBM_STYLE
                grid[cy][cx] = (glyph, style)

        # ABM trails
        for abm in e.abms:
            for tx, ty in abm.trail[:-1]:
                if 0 <= tx < W and 0 <= ty < H:
                    existing = grid[ty][tx]
                    if existing[1] in (sprites.CITY_STYLE, sprites.BASE_STYLE):
                        continue
                    grid[ty][tx] = (sprites.ABM_TRAIL_GLYPH, sprites.ABM_TRAIL_STYLE)
        # ABM heads
        for abm in e.abms:
            cx, cy = abm.cell()
            if 0 <= cx < W and 0 <= cy < H:
                grid[cy][cx] = (sprites.ABM_GLYPH, sprites.ABM_STYLE)

        # Explosions — draw on top of almost everything.
        for ex in e.explosions:
            r = ex.radius()
            ring_glyph, ring_style, core_glyph, core_style = sprites.explosion_visuals(
                r, ex.age, 20, frame,
            )
            # Bresenham-ish filled disk up to radius r.
            rr = max(0.5, r)
            ri = int(rr) + 1
            for dy in range(-ri, ri + 1):
                for dx in range(-ri, ri + 1):
                    dist = (dx * dx + dy * dy) ** 0.5
                    if dist > rr:
                        continue
                    px = ex.x + dx
                    py = ex.y + dy
                    if not (0 <= px < W and 0 <= py < H):
                        continue
                    if dist < 0.6:
                        grid[py][px] = (core_glyph, core_style)
                    else:
                        grid[py][px] = (ring_glyph, ring_style)

        # Crosshair — LAST (on top of explosions too).
        cx, cy = e.cursor_x, e.cursor_y
        ch_style = (sprites.CROSSHAIR_STYLE if (frame & 1) == 0
                    else sprites.CROSSHAIR_DIM_STYLE)
        if 0 <= cx < W and 0 <= cy < H:
            grid[cy][cx] = (sprites.CROSSHAIR_CENTRE, ch_style)
        for (dx, dy) in ((0, -1), (0, 1), (-1, 0), (1, 0)):
            tx, ty = cx + dx, cy + dy
            if 0 <= tx < W and 0 <= ty < H:
                # Only place the tick if the cell was background-ish
                # (don't overwrite city/base/explosion).
                existing = grid[ty][tx]
                if existing[0] in (sprites.FIELD_BG_BLANK, sprites.STAR_GLYPH):
                    grid[ty][tx] = (sprites.CROSSHAIR_TICK, ch_style)

        return grid

    # --- render_line ----------------------------------------------------

    def render_line(self, y: int) -> Strip:
        width = self.size.width
        height = self.size.height
        field_w, field_h = self.field_pixel_size()
        off_x = max(0, (width - field_w) // 2)
        off_y = max(0, (height - field_h) // 2)

        if y < off_y or y >= off_y + field_h:
            return Strip([Segment(self._blank(width), sprites.FIELD_BG)], width)

        key = (self._frame, self.engine.tick_count,
               self.engine.cursor_x, self.engine.cursor_y,
               len(self.engine.icbms), len(self.engine.abms),
               len(self.engine.explosions), field_w, field_h)
        cache = self._matrix_cache
        if cache is None or cache[0] != key:
            matrix = self._build_field_matrix()
            self._matrix_cache = (key, matrix)
        else:
            matrix = cache[1]

        local_y = y - off_y
        row = matrix[local_y]

        segs: list[Segment] = []
        if off_x > 0:
            segs.append(Segment(self._blank(off_x), sprites.FIELD_BG))

        # Run-length encode consecutive same-style segments.
        run_style = row[0][1]
        run_text = [row[0][0]]
        for i in range(1, field_w):
            glyph, style = row[i]
            if style is run_style:
                run_text.append(glyph)
            else:
                segs.append(Segment("".join(run_text), run_style))
                run_style = style
                run_text = [glyph]
        segs.append(Segment("".join(run_text), run_style))

        right_pad = width - off_x - field_w
        if right_pad > 0:
            segs.append(Segment(self._blank(right_pad), sprites.FIELD_BG))
        return Strip(segs, width)

    # --- mouse ----------------------------------------------------------

    def _event_to_tile(self, event: events.MouseEvent) -> tuple[int, int] | None:
        """Convert a widget-local mouse event to a field (x, y). Accounts
        for the field centring within the widget."""
        width = self.size.width
        height = self.size.height
        off_x = max(0, (width - FIELD_W) // 2)
        off_y = max(0, (height - FIELD_H) // 2)
        tx = event.x - off_x
        ty = event.y - off_y
        if 0 <= tx < FIELD_W and 0 <= ty < FIELD_H:
            return (tx, ty)
        return None

    def on_mouse_down(self, event: events.MouseDown) -> None:
        spot = self._event_to_tile(event)
        if spot is None:
            return
        # Left click: move crosshair AND fire.
        self.post_message(MouseFire(spot[0], spot[1]))


# ---- status panel -------------------------------------------------------


class StatusPanel(Static):
    """Side panel with score / wave / cities / ammo + hotkeys."""

    def __init__(self, engine: Engine) -> None:
        super().__init__()
        self.engine = engine
        self.border_title = "STATUS"
        self._last_snapshot: tuple | None = None

    def refresh_panel(self) -> None:
        snap = self.engine.snapshot()
        key = (snap["score"], snap["high_score"], snap["wave"],
               snap["cities_alive"], snap["ammo_total"],
               snap["bases_alive"], snap["icbms_in_flight"],
               snap["paused"], snap["game_over"], snap["between_waves"])
        if key == self._last_snapshot:
            return
        self._last_snapshot = key

        e = self.engine
        t = Text()
        t.append("Score     ", style="bold")
        t.append(f"{snap['score']:>8,}\n", style="bold rgb(240,200,100)")
        t.append("High      ", style="bold")
        t.append(f"{snap['high_score']:>8,}\n", style="bold rgb(240,200,100)")
        t.append("\n")
        t.append("Wave      ", style="bold")
        t.append(f"{snap['wave']:>8}\n", style="bold rgb(120,210,230)")
        # Cities row — icons
        t.append("Cities    ")
        city_ico = "".join("◆" if c.alive else "·" for c in e.cities)
        t.append(f"{city_ico:>8}\n", style="rgb(120,210,230)")
        t.append("\n")
        t.append("Bases & Ammo\n", style="bold")
        for b in e.bases:
            label = f"  b{b.slot + 1:>1} "
            t.append(label)
            if b.destroyed:
                t.append(" destroyed\n", style="rgb(140,80,80)")
            else:
                # Ammo bar: one char per shot, coloured by count.
                bar = "█" * b.ammo + "░" * (10 - b.ammo)
                t.append(f"{bar:<10}\n",
                         style=("bold rgb(90,220,120)" if b.ammo > 4
                                else "bold rgb(240,180,80)" if b.ammo > 0
                                else "rgb(140,140,140)"))
        t.append("\n")
        t.append("In flight  ", style="bold")
        t.append(f"{snap['icbms_in_flight']:>3}\n", style="rgb(240,120,120)")
        if snap["game_over"]:
            t.append("\n  GAME OVER  \n", style="bold white on rgb(180,40,40)")
            t.append("press [bold]n[/] for new game\n", style="dim")
        elif snap["paused"]:
            t.append("\n  PAUSED  \n", style="bold black on rgb(240,200,100)")
        elif snap["between_waves"]:
            t.append("\n  WAVE CLEAR  \n", style="bold black on rgb(120,210,230)")
        else:
            t.append("\n")
            t.append("↑↓←→ aim\n", style="dim")
            t.append("space fire\n", style="dim")
            t.append("p pause · s sound\n", style="dim")
            t.append("? help · q quit\n", style="dim")
        self.update(t)


class FlashBar(Static):
    def set_message(self, msg: str) -> None:
        self.update(Text.from_markup(msg))


# ---- app ---------------------------------------------------------------


class MissileCommandApp(App):
    CSS_PATH = "tui.tcss"
    TITLE = "Missile Command — Terminal"

    BINDINGS = [
        Binding("q", "quit", "Quit"),
        Binding("n", "new_game", "New"),
        Binding("s", "toggle_sound", "Sound"),
        Binding("question_mark", "help", "Help"),
        Binding("p", "pause", "Pause"),
        Binding("escape", "pause", "Pause", show=False),
        # Crosshair movement + fire.
        Binding("left",  "move(-1,0)", "←", show=False, priority=True),
        Binding("right", "move(1,0)",  "→", show=False, priority=True),
        Binding("up",    "move(0,-1)", "↑", show=False, priority=True),
        Binding("down",  "move(0,1)",  "↓", show=False, priority=True),
        Binding("h", "move(-1,0)", "h", show=False, priority=True),
        Binding("l", "move(1,0)",  "l", show=False, priority=True),
        Binding("k", "move(0,-1)", "k", show=False, priority=True),
        Binding("j", "move(0,1)",  "j", show=False, priority=True),
        Binding("space", "fire", "fire", show=False, priority=True),
        Binding("f",     "fire", "fire", show=False, priority=True),
    ]

    # Sim tick cadence.
    SIM_TICK = 0.050
    # Animation pulse for sprite frame swap.
    ANIM_TICK = 0.160

    def __init__(self) -> None:
        super().__init__()
        self._state = state_mod.load()
        self.engine = Engine()
        self.engine.high_score = int(self._state.get("high_score", 0))
        self.sounds = Sounds(enabled=bool(self._state.get("sound_enabled", False)))
        self.field_view = FieldView(self.engine)
        self.status_panel = StatusPanel(self.engine)
        self.flash_bar = FlashBar(" ", id="flash-bar")
        # Engine → sound wiring
        self.engine.on("fire_abm",       lambda a: self.sounds.play("fire"))
        self.engine.on("fire_dry",       lambda: self.sounds.play("dry"))
        self.engine.on("explosion",      lambda e: self.sounds.play("explode"))
        self.engine.on("icbm_killed",    lambda i: self.sounds.play("cascade"))
        self.engine.on("city_destroyed", lambda c: self.sounds.play("city_lost"))
        self.engine.on("base_destroyed", lambda b: self.sounds.play("base_lost"))
        self.engine.on("wave_clear",     lambda w: self.sounds.play("wave"))
        self.engine.on("game_over",      lambda r: self.sounds.play("game_over"))
        self._game_over_shown = False

    def compose(self) -> ComposeResult:
        yield Header(show_clock=False)
        with Horizontal(id="body"):
            with Vertical(id="field-col"):
                yield self.field_view
                yield self.flash_bar
            with Vertical(id="side"):
                yield self.status_panel
        yield Footer()

    async def on_mount(self) -> None:
        self.field_view.border_title = f"WAVE {self.engine.wave}"
        self.status_panel.refresh_panel()
        self._update_header()
        self._show_hint()
        self.set_interval(self.SIM_TICK, self._sim_tick)
        self.set_interval(self.ANIM_TICK, self._anim_pulse)

    # --- loops ---------------------------------------------------------

    def _sim_tick(self) -> None:
        self.engine.tick()
        self.field_view.refresh()
        self.status_panel.refresh_panel()
        self._update_header()
        if self.engine.game_over and not self._game_over_shown:
            self._game_over_shown = True
            self._save_state()
            self._show_game_over()

    def _anim_pulse(self) -> None:
        self.field_view._frame += 1
        self.field_view.refresh()

    # --- actions -------------------------------------------------------

    def action_move(self, dx: str, dy: str) -> None:
        self.engine.move_cursor(int(dx), int(dy))

    def action_fire(self) -> None:
        ok = self.engine.fire()
        if ok:
            self.flash_bar.set_message("[dim]firing…[/]")
        else:
            self.flash_bar.set_message("[bold red]OUT OF AMMO[/]")

    def action_pause(self) -> None:
        if self.engine.game_over:
            return
        # If a PauseScreen is already on the stack (because the modal
        # dismissed itself via its own binding, then this action fired
        # from the app-level binding too), no-op: the dismiss callback
        # is responsible for flipping engine.paused back off.
        if any(isinstance(s, PauseScreen) for s in self.screen_stack):
            return
        if not self.engine.paused:
            self.engine.toggle_pause()
            self.status_panel.refresh_panel()
            self.push_screen(PauseScreen(), lambda _r: self._resume_pause())
        else:
            # Paused but no modal (shouldn't happen in practice — belt
            # and suspenders for restart/new-game edges).
            self._resume_pause()

    def _resume_pause(self) -> None:
        if self.engine.paused:
            self.engine.toggle_pause()
        self.status_panel.refresh_panel()
        self.flash_bar.set_message("[dim]resumed[/]")

    def action_new_game(self) -> None:
        self.engine.restart()
        self.engine.high_score = int(self._state.get("high_score", 0))
        self._game_over_shown = False
        while len(self.screen_stack) > 1:
            self.pop_screen()
        self.field_view._matrix_cache = None
        self.field_view.refresh()
        self.status_panel.refresh_panel()
        self.flash_bar.set_message("[bold green]NEW GAME[/]")
        self._update_header()

    def action_toggle_sound(self) -> None:
        if not self.sounds.available:
            self.flash_bar.set_message(
                "[red]no audio player[/] (install paplay / aplay / afplay)"
            )
            return
        on = self.sounds.toggle()
        self._state["sound_enabled"] = on
        state_mod.save(self._state)
        self.flash_bar.set_message(
            f"[bold {'green' if on else 'yellow'}]sound {'on' if on else 'off'}[/]"
        )

    def action_help(self) -> None:
        if len(self.screen_stack) > 1:
            return
        self.push_screen(HelpScreen())

    # --- mouse handler -------------------------------------------------

    def on_mouse_fire(self, msg: MouseFire) -> None:
        """Textual routes MouseFire messages here by snake_case class name."""
        self.engine.set_cursor(msg.x, msg.y)
        self.action_fire()

    # --- helpers -------------------------------------------------------

    def _save_state(self) -> None:
        new_high = state_mod.record_high_score(self._state, self.engine.score)
        self._state["sound_enabled"] = self.sounds.enabled
        state_mod.save(self._state)
        self._new_high = new_high

    def _show_game_over(self) -> None:
        new_high = getattr(self, "_new_high", False)

        def _after(choice: str | None) -> None:
            if choice == "new":
                self.action_new_game()
            elif choice == "quit":
                self.exit()

        self.push_screen(
            GameOverScreen(
                score=self.engine.score,
                high_score=self.engine.high_score,
                wave=self.engine.wave,
                reason=self.engine.game_over_reason or "Game over.",
                new_record=new_high,
            ),
            _after,
        )

    def _update_header(self) -> None:
        s = self.engine.snapshot()
        self.sub_title = (
            f"score {s['score']:,}  ·  hi {s['high_score']:,}  ·  "
            f"wave {s['wave']}  ·  cities {s['cities_alive']}/{s['total_cities']}  ·  "
            f"ammo {s['ammo_total']}"
        )
        self.field_view.border_title = f"WAVE {s['wave']}"

    def _show_hint(self) -> None:
        self.flash_bar.set_message(
            "[dim]↑↓←→ aim · space fire · mouse click to fire · p pause · ? help[/]"
        )


# ---- RL hooks ----------------------------------------------------------

from . import rl_hooks as _rl_hooks  # noqa: E402


def _app_game_state_vector(self):
    return _rl_hooks.state_vector(self.engine)


def _app_game_reward(self, prev_score: int, prev_alive: bool) -> float:
    prev_cities = getattr(self, "_rl_prev_cities",
                          sum(1 for c in self.engine.cities if c.alive))
    prev_bases = getattr(self, "_rl_prev_bases",
                         sum(1 for b in self.engine.bases if not b.destroyed))
    prev_go = getattr(self, "_rl_prev_game_over", False)
    r = _rl_hooks.compute_reward(prev_score, prev_cities, prev_bases,
                                 prev_go, self.engine)
    self._rl_prev_cities = sum(1 for c in self.engine.cities if c.alive)
    self._rl_prev_bases = sum(1 for b in self.engine.bases if not b.destroyed)
    self._rl_prev_game_over = self.engine.game_over
    return r


def _app_is_terminal(self) -> bool:
    return _rl_hooks.is_terminal(self.engine)


def _app_reset_game(self) -> None:
    self.engine.restart()
    self._rl_prev_cities = sum(1 for c in self.engine.cities if c.alive)
    self._rl_prev_bases = sum(1 for b in self.engine.bases if not b.destroyed)
    self._rl_prev_game_over = False


MissileCommandApp.game_state_vector = _app_game_state_vector
MissileCommandApp.game_reward = _app_game_reward
MissileCommandApp.is_terminal = _app_is_terminal
MissileCommandApp.reset_game = _app_reset_game


def run() -> None:
    app = MissileCommandApp()
    try:
        app.run()
    finally:
        import sys
        sys.stdout.write(
            "\033[?1000l\033[?1002l\033[?1003l"
            "\033[?1006l\033[?1015l\033[?25h"
        )
        sys.stdout.flush()
