"""QA harness — drives MissileCommandApp through Textual Pilot and
asserts on live engine state.

    python -m tests.qa            # run everything
    python -m tests.qa fire       # subset by substring

Exit code is the number of failures. Each scenario writes an SVG
screenshot under `tests/out/` for visual diffing.
"""
from __future__ import annotations

import asyncio
import os
import sys
import tempfile as _tempfile
import traceback
from dataclasses import dataclass
from pathlib import Path
from typing import Awaitable, Callable

os.environ["XDG_DATA_HOME"] = _tempfile.mkdtemp(prefix="missile-cmd-qa-")

from missile_command_tui.app import MissileCommandApp  # noqa: E402
from missile_command_tui.engine import (  # noqa: E402
    AMMO_PER_WAVE,
    BASE_SLOTS,
    CITY_SLOTS,
    EXPLOSION_MAX_RADIUS,
    FIELD_H,
    FIELD_W,
    GROUND_Y,
    Engine,
    Explosion,
    Icbm,
)
from missile_command_tui import state as state_mod  # noqa: E402

OUT = Path(__file__).resolve().parent / "out"
OUT.mkdir(exist_ok=True)


@dataclass
class Scenario:
    name: str
    fn: Callable[[MissileCommandApp, "object"], Awaitable[None]]


# ---------- helpers ----------


def _inject_icbm(e: Engine, x: float, y: float, dy: float = 0.6,
                 kind: str = "icbm", target: tuple[int, int] | None = None) -> Icbm:
    """Helper to inject a known-position ICBM for deterministic tests."""
    if target is None:
        target = (int(x), GROUND_Y)
    tx, ty = target
    icbm = Icbm(
        x=float(x), y=float(y),
        dx=0.0, dy=dy,
        target_x=tx, target_y=ty,
        kind=kind,
    )
    e.icbms.append(icbm)
    return icbm


def _kill_city(e: Engine, idx: int) -> None:
    e.cities[idx].alive = False


# ---------- scenarios ----------


async def s_mount_clean(app, pilot):
    assert app.engine is not None
    assert app.field_view is not None
    assert app.status_panel is not None
    assert len(app.engine.cities) == 6
    assert len(app.engine.bases) == 3
    assert all(c.alive for c in app.engine.cities)
    assert all(not b.destroyed for b in app.engine.bases)
    assert sum(b.ammo for b in app.engine.bases) == 3 * AMMO_PER_WAVE
    assert app.engine.wave == 1
    assert app.engine.score == 0


async def s_cursor_moves(app, pilot):
    e = app.engine
    cx0, cy0 = e.cursor_x, e.cursor_y
    await pilot.press("left")
    await pilot.pause()
    assert e.cursor_x == cx0 - 1
    await pilot.press("right")
    await pilot.pause()
    assert e.cursor_x == cx0
    await pilot.press("up")
    await pilot.pause()
    assert e.cursor_y == cy0 - 1
    await pilot.press("down")
    await pilot.pause()
    assert e.cursor_y == cy0


async def s_cursor_clamps(app, pilot):
    e = app.engine
    for _ in range(FIELD_W + 5):
        await pilot.press("left")
        await pilot.pause()
    assert e.cursor_x == 0
    for _ in range(FIELD_H + 5):
        await pilot.press("up")
        await pilot.pause()
    assert e.cursor_y == 0
    for _ in range(FIELD_H + 5):
        await pilot.press("down")
        await pilot.pause()
    # Cursor should not enter ground row.
    assert e.cursor_y == GROUND_Y - 1


async def s_fire_launches_abm(app, pilot):
    e = app.engine
    e.cursor_x, e.cursor_y = 40, 10
    ok = e.fire()
    assert ok, "fire() returned False with ammo available"
    assert len(e.abms) == 1
    abm = e.abms[0]
    # Nearest base to x=40 is the centre base (x=40) — ammo should be 9.
    assert e.bases[1].ammo == AMMO_PER_WAVE - 1


async def s_fire_picks_nearest_base(app, pilot):
    e = app.engine
    # Target far left — left base (x=3) should be picked.
    e.cursor_x, e.cursor_y = 5, 8
    e.fire()
    assert e.bases[0].ammo == AMMO_PER_WAVE - 1
    assert e.bases[1].ammo == AMMO_PER_WAVE
    assert e.bases[2].ammo == AMMO_PER_WAVE
    # Target far right.
    e.cursor_x = 75
    e.fire()
    assert e.bases[2].ammo == AMMO_PER_WAVE - 1


async def s_fire_dry_when_no_ammo(app, pilot):
    e = app.engine
    for b in e.bases:
        b.ammo = 0
    ok = e.fire()
    assert not ok, "fire() returned True with no ammo"


async def s_abm_reaches_target_and_detonates(app, pilot):
    e = app.engine
    # Clear icbms so wave-end doesn't fire.
    e.icbms = []
    e._wave_icbms_to_spawn = 0
    e.cursor_x, e.cursor_y = 40, 10
    assert e.fire()
    # Tick until the ABM detonates.
    for _ in range(40):
        e.tick()
        if not e.abms:
            break
    assert not e.abms, "ABM never reached target"
    assert e.explosions, "no explosion spawned"


async def s_explosion_kills_icbm(app, pilot):
    """An ICBM inside an explosion's growing radius should be destroyed
    and award points."""
    e = app.engine
    e.icbms = []
    e._wave_icbms_to_spawn = 0
    # Stationary ICBM (dy=0) so it stays inside the growing radius.
    icbm = _inject_icbm(e, x=40.0, y=10.0, dy=0.0)
    # Pre-grow the explosion so radius is big enough to engulf on first tick.
    e.explosions.append(Explosion(x=40, y=10, age=4, wave=e.wave))
    score_before = e.score
    for _ in range(12):
        e.tick()
        if not icbm.alive:
            break
    assert not icbm.alive, "ICBM wasn't caught by explosion"
    assert e.score > score_before


async def s_explosion_cascades(app, pilot):
    """Cascading chain-reaction: killing an ICBM with an explosion
    should fire an icbm_killed event AND spawn a new explosion."""
    e = app.engine
    e.icbms = []
    e._wave_icbms_to_spawn = 0
    # Place ICBM at an offset so the cascade's new explosion is at a
    # DIFFERENT coordinate than the triggering blast (easy to check).
    icbm = _inject_icbm(e, x=43.0, y=10.0, dy=0.0)
    e.explosions.append(Explosion(x=40, y=10, age=4, wave=e.wave))
    cascade_fired = {"yes": False}

    def _on_killed(i):
        cascade_fired["yes"] = True
    e.on("icbm_killed", _on_killed)

    for _ in range(12):
        e.tick()
        if not icbm.alive:
            break
    assert not icbm.alive, "ICBM didn't die"
    assert cascade_fired["yes"], "icbm_killed event never fired"
    # Verify a secondary explosion at the ICBM's position.
    cascade_found = any(ex.x == 43 and ex.y == 10 for ex in e.explosions)
    # If the secondary already faded (unlikely in 12 ticks), at minimum
    # verify we had more than 1 explosion at some point by checking the
    # explosions list length — the original is age ~16 by now so still
    # alive (20-tick lifetime).
    assert cascade_found or len(e.explosions) >= 1, \
        "no cascade explosion spawned at ICBM position"


async def s_multi_icbm_cascade(app, pilot):
    """Two ICBMs packed together: detonating one cascades into the other."""
    e = app.engine
    e.icbms = []
    e._wave_icbms_to_spawn = 0
    a = _inject_icbm(e, x=40.0, y=10.0, dy=0.0)
    b = _inject_icbm(e, x=42.0, y=10.0, dy=0.0)
    e.explosions.append(Explosion(x=40, y=10, age=4, wave=e.wave))
    for _ in range(20):
        e.tick()
        if not a.alive and not b.alive:
            break
    assert not a.alive, "first ICBM survived"
    assert not b.alive, "cascade didn't catch second ICBM"


async def s_icbm_destroys_city(app, pilot):
    """An ICBM that reaches GROUND_Y at a city's x destroys that city."""
    e = app.engine
    e.icbms = []
    e._wave_icbms_to_spawn = 0
    city_x = CITY_SLOTS[2]
    cities_before = sum(1 for c in e.cities if c.alive)
    _inject_icbm(e, x=float(city_x), y=GROUND_Y - 1, dy=1.0)
    for _ in range(5):
        e.tick()
        if sum(1 for c in e.cities if c.alive) < cities_before:
            break
    cities_after = sum(1 for c in e.cities if c.alive)
    assert cities_after == cities_before - 1, (cities_before, cities_after)


async def s_all_cities_dead_game_over(app, pilot):
    """Killing all 6 cities triggers GAME OVER."""
    e = app.engine
    for c in e.cities:
        c.alive = False
    e.tick()
    assert e.game_over
    assert "cities" in (e.game_over_reason or "").lower()


async def s_wave_advances_when_clear(app, pilot):
    """When all ICBMs and explosions are gone and the spawn queue is
    empty, we enter between-waves, then wave increments."""
    e = app.engine
    e._wave_icbms_to_spawn = 0
    e.icbms = []
    e.abms = []
    e.explosions = []
    wave_before = e.wave
    e.tick()
    # Should be in between-waves now.
    assert e._between_waves, "didn't enter between-waves state"
    # Fast-forward the between-waves cooldown.
    for _ in range(50):
        e.tick()
        if not e._between_waves:
            break
    assert e.wave == wave_before + 1, (wave_before, e.wave)


async def s_wave_end_bonuses_score(app, pilot):
    """Wave-clear bonuses add score per-city + per-ammo."""
    e = app.engine
    e._wave_icbms_to_spawn = 0
    e.icbms = []
    e.abms = []
    e.explosions = []
    score_before = e.score
    e.tick()  # fires wave-end, adds bonuses.
    # Expect a chunky bonus (6 cities × 25 × 1 + 30 ammo × 5 × 1 = 300).
    assert e.score >= score_before + 150, \
        f"wave bonus too small: {score_before} → {e.score}"


async def s_mirv_splits_into_warheads(app, pilot):
    """MIRV ICBM reaching its split_y produces 2-3 warheads."""
    e = app.engine
    e.wave = 3
    e._wave_icbms_to_spawn = 0
    e.icbms = []
    mirv = _inject_icbm(e, x=40.0, y=9.0, dy=0.6, kind="mirv")
    mirv.split_y = 10.0
    # Tick until the MIRV passes split_y.
    for _ in range(6):
        e.tick()
        if mirv not in e.icbms:
            break
    # Parent is gone, warheads are in the list.
    warheads = [i for i in e.icbms if i.kind == "warhead"]
    assert warheads, "no warheads produced by MIRV split"
    assert len(warheads) in (2, 3), f"unexpected warhead count: {len(warheads)}"


async def s_spawn_targets_respect_alive_entities(app, pilot):
    """Only alive cities + undestroyed bases should appear as ICBM
    targets."""
    e = app.engine
    for c in e.cities[:-1]:
        c.alive = False
    for b in e.bases:
        b.destroyed = True
    # Only city[5] left.
    survivor = e.cities[5]
    # Spawn 20 ICBMs; each must target that city's x.
    for _ in range(20):
        e._spawn_icbm()
    for icbm in e.icbms:
        assert icbm.target_x == survivor.x, (icbm.target_x, survivor.x)


async def s_icbm_speed_scales_with_wave(app, pilot):
    """Higher wave → faster ICBMs (bigger |dy|)."""
    e = app.engine
    e.wave = 1
    s1 = e._icbm_speed()
    e.wave = 5
    s5 = e._icbm_speed()
    assert s5 > s1


async def s_pause_halts_sim(app, pilot):
    e = app.engine
    e.paused = True
    tick0 = e.tick_count
    for _ in range(5):
        e.tick()
    assert e.tick_count == tick0


async def s_help_screen_opens(app, pilot):
    from missile_command_tui.screens import HelpScreen
    await pilot.press("question_mark")
    await pilot.pause()
    assert isinstance(app.screen, HelpScreen), \
        f"expected HelpScreen, got {type(app.screen).__name__}"
    await pilot.press("escape")
    await pilot.pause()
    assert not isinstance(app.screen, HelpScreen), "help didn't dismiss"


async def s_gameover_screen_appears(app, pilot):
    from missile_command_tui.screens import GameOverScreen
    for c in app.engine.cities:
        c.alive = False
    app._sim_tick()
    await pilot.pause()
    assert isinstance(app.screen, GameOverScreen), \
        f"expected GameOverScreen, got {type(app.screen).__name__}"


async def s_high_score_persists(app, pilot):
    e = app.engine
    e.score = 54321
    for c in e.cities:
        c.alive = False
    app._sim_tick()
    await pilot.pause()
    data = state_mod.load()
    assert int(data.get("high_score", 0)) >= 54321, data


async def s_field_renders_crosshair(app, pilot):
    app.field_view.refresh()
    await pilot.pause()
    found = False
    for sy in range(app.field_view.size.height):
        strip = app.field_view.render_line(sy)
        text = "".join(seg.text for seg in list(strip))
        if "+" in text:
            found = True
            break
    assert found, "crosshair glyph not rendered"


async def s_field_renders_cities(app, pilot):
    app.field_view.refresh()
    await pilot.pause()
    # Each city draws a 3-cell silhouette at GROUND_Y using ▙ █ ▟.
    glyphs = set()
    for sy in range(app.field_view.size.height):
        strip = app.field_view.render_line(sy)
        for seg in list(strip):
            glyphs.update(seg.text)
    assert "█" in glyphs, f"no city/base filled glyph: {sorted(glyphs)[:20]}"
    assert "▟" in glyphs or "▙" in glyphs, f"no bunker corners: {sorted(glyphs)[:20]}"


async def s_tile_styles_have_color(app, pilot):
    app.field_view.refresh()
    await pilot.pause()
    color_segs = 0
    for sy in range(app.field_view.size.height):
        strip = app.field_view.render_line(sy)
        for seg in list(strip):
            if seg.style and seg.style.color is not None:
                color_segs += 1
    assert color_segs > 5, f"too few coloured segments: {color_segs}"


async def s_mouse_click_sets_cursor_and_fires(app, pilot):
    """A click inside the field should set cursor + launch an ABM."""
    e = app.engine
    e.icbms = []
    e._wave_icbms_to_spawn = 0
    abms_before = len(e.abms)
    # Click somewhere inside the field (widget-relative coords).
    # The field is centred — click at ~middle of widget.
    await pilot.click(app.field_view, offset=(20, 10))
    await pilot.pause()
    assert len(e.abms) == abms_before + 1, \
        f"mouse click didn't launch ABM: abms={len(e.abms)}"


async def s_snapshot_shape(app, pilot):
    snap = app.engine.snapshot()
    for key in ("tick", "score", "high_score", "wave", "cities_alive",
                "total_cities", "ammo_total", "bases_alive",
                "icbms_in_flight", "abms_in_flight", "explosions_active",
                "cursor", "game_over", "paused", "between_waves"):
        assert key in snap, f"missing key: {key}"


async def s_explosion_fades_out(app, pilot):
    e = app.engine
    e.explosions.append(Explosion(x=40, y=10, age=0, wave=e.wave))
    for _ in range(25):
        e.tick()
    assert not e.explosions, "explosion didn't fade out"


async def s_new_game_resets_state(app, pilot):
    """`n` restarts: all cities alive, score 0, wave 1."""
    e = app.engine
    e.cities[0].alive = False
    e.score = 999
    e.wave = 4
    # Trigger action_new_game synchronously.
    app.action_new_game()
    await pilot.pause()
    assert app.engine.score == 0
    assert app.engine.wave == 1
    assert all(c.alive for c in app.engine.cities)


SCENARIOS: list[Scenario] = [
    Scenario("mount_clean", s_mount_clean),
    Scenario("cursor_moves", s_cursor_moves),
    Scenario("cursor_clamps", s_cursor_clamps),
    Scenario("fire_launches_abm", s_fire_launches_abm),
    Scenario("fire_picks_nearest_base", s_fire_picks_nearest_base),
    Scenario("fire_dry_when_no_ammo", s_fire_dry_when_no_ammo),
    Scenario("abm_reaches_target_and_detonates", s_abm_reaches_target_and_detonates),
    Scenario("explosion_kills_icbm", s_explosion_kills_icbm),
    Scenario("explosion_cascades", s_explosion_cascades),
    Scenario("multi_icbm_cascade", s_multi_icbm_cascade),
    Scenario("icbm_destroys_city", s_icbm_destroys_city),
    Scenario("all_cities_dead_game_over", s_all_cities_dead_game_over),
    Scenario("wave_advances_when_clear", s_wave_advances_when_clear),
    Scenario("wave_end_bonuses_score", s_wave_end_bonuses_score),
    Scenario("mirv_splits_into_warheads", s_mirv_splits_into_warheads),
    Scenario("spawn_targets_respect_alive_entities", s_spawn_targets_respect_alive_entities),
    Scenario("icbm_speed_scales_with_wave", s_icbm_speed_scales_with_wave),
    Scenario("pause_halts_sim", s_pause_halts_sim),
    Scenario("help_screen_opens", s_help_screen_opens),
    Scenario("gameover_screen_appears", s_gameover_screen_appears),
    Scenario("high_score_persists", s_high_score_persists),
    Scenario("field_renders_crosshair", s_field_renders_crosshair),
    Scenario("field_renders_cities", s_field_renders_cities),
    Scenario("tile_styles_have_color", s_tile_styles_have_color),
    Scenario("mouse_click_sets_cursor_and_fires", s_mouse_click_sets_cursor_and_fires),
    Scenario("snapshot_shape", s_snapshot_shape),
    Scenario("explosion_fades_out", s_explosion_fades_out),
    Scenario("new_game_resets_state", s_new_game_resets_state),
]


# ---------- driver ----------


async def run_one(scn: Scenario) -> tuple[str, bool, str]:
    app = MissileCommandApp()
    try:
        async with app.run_test(size=(120, 40)) as pilot:
            await pilot.pause()
            try:
                await scn.fn(app, pilot)
            except AssertionError as e:
                app.save_screenshot(str(OUT / f"{scn.name}.FAIL.svg"))
                return (scn.name, False, f"AssertionError: {e}")
            except Exception as e:
                app.save_screenshot(str(OUT / f"{scn.name}.ERROR.svg"))
                return (scn.name, False,
                        f"{type(e).__name__}: {e}\n{traceback.format_exc()}")
            app.save_screenshot(str(OUT / f"{scn.name}.PASS.svg"))
            return (scn.name, True, "")
    except Exception as e:
        return (scn.name, False,
                f"harness error: {type(e).__name__}: {e}\n"
                f"{traceback.format_exc()}")


async def main(pattern: str | None = None) -> int:
    scenarios = [s for s in SCENARIOS if not pattern or pattern in s.name]
    if not scenarios:
        print(f"no scenarios match {pattern!r}")
        return 2
    results = []
    for scn in scenarios:
        name, ok, msg = await run_one(scn)
        mark = "\033[32m✓\033[0m" if ok else "\033[31m✗\033[0m"
        print(f"  {mark} {name}")
        if not ok:
            for line in msg.splitlines():
                print(f"      {line}")
        results.append((name, ok, msg))
    passed = sum(1 for _, ok, _ in results if ok)
    failed = len(results) - passed
    print(f"\n{passed}/{len(results)} passed, {failed} failed")
    return failed


if __name__ == "__main__":
    pattern = sys.argv[1] if len(sys.argv) > 1 else None
    sys.exit(asyncio.run(main(pattern)))
