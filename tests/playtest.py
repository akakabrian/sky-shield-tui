"""End-to-end playtest — drives MissileCommandApp through Textual Pilot
and exercises the full player gesture: boot → move crosshair → fire ABM →
verify explosion + ICBM kill → pause → quit.

    python -m tests.playtest

Exits 0 on success, 1 with a stack trace on failure. Saves a PASS/FAIL
SVG screenshot under ``tests/out/`` for visual confirmation.
"""
from __future__ import annotations

import asyncio
import os
import sys
import tempfile
import traceback
from pathlib import Path

os.environ["XDG_DATA_HOME"] = tempfile.mkdtemp(prefix="missile-cmd-playtest-")

from missile_command_tui.app import MissileCommandApp  # noqa: E402
from missile_command_tui.engine import (  # noqa: E402
    GROUND_Y,
    Explosion,
    Icbm,
)
from missile_command_tui.screens import PauseScreen  # noqa: E402

OUT = Path(__file__).resolve().parent / "out"
OUT.mkdir(exist_ok=True)


async def _run() -> None:
    app = MissileCommandApp()
    async with app.run_test(size=(120, 40)) as pilot:
        await pilot.pause()
        e = app.engine

        # 1. Boot — fresh-game invariants.
        assert len(e.cities) == 6 and all(c.alive for c in e.cities)
        assert len(e.bases) == 3 and all(not b.destroyed for b in e.bases)
        assert e.wave == 1 and e.score == 0
        assert not e.game_over and not e.paused

        # Freeze the spawner so we can reason about what lands on screen.
        e.icbms = []
        e.abms = []
        e.explosions = []
        e._wave_icbms_to_spawn = 0

        # 2. Move crosshair — left three, up two.
        cx0, cy0 = e.cursor_x, e.cursor_y
        for _ in range(3):
            await pilot.press("left")
        for _ in range(2):
            await pilot.press("up")
        await pilot.pause()
        assert e.cursor_x == cx0 - 3, (cx0, e.cursor_x)
        assert e.cursor_y == cy0 - 2, (cy0, e.cursor_y)

        # 3. Plant a stationary ICBM right under the crosshair so the ABM
        #    we're about to launch has something to catch.
        target_x, target_y = e.cursor_x, e.cursor_y
        icbm = Icbm(
            x=float(target_x), y=float(target_y),
            dx=0.0, dy=0.0,
            target_x=target_x, target_y=GROUND_Y,
            kind="icbm",
        )
        e.icbms.append(icbm)

        # 4. Fire — one ABM should launch and consume ammo.
        ammo_before = sum(b.ammo for b in e.bases)
        await pilot.press("space")
        await pilot.pause()
        assert len(e.abms) == 1, f"ABM didn't launch: {len(e.abms)}"
        assert sum(b.ammo for b in e.bases) == ammo_before - 1

        # 5. Tick the sim until the ABM reaches target and detonates,
        #    then until the growing blast engulfs the stationary ICBM.
        score_before = e.score
        for _ in range(40):
            e.tick()
            if not e.abms and not icbm.alive:
                break
        assert not e.abms, "ABM never reached its target"
        assert any(isinstance(ex, Explosion) for ex in e.explosions), \
            "no explosion spawned"
        assert not icbm.alive, "ICBM wasn't caught by the blast"
        assert e.score > score_before, "kill didn't award points"

        # 6. Pause — Textual pushes a PauseScreen modal.
        await pilot.press("p")
        await pilot.pause()
        assert e.paused, "engine didn't pause"
        assert isinstance(app.screen, PauseScreen), \
            f"expected PauseScreen, got {type(app.screen).__name__}"

        # 7. Resume + quit — dismiss the modal, then quit the app cleanly.
        #    The modal's on_key handler dismisses on any key, and its
        #    dismiss callback clears engine.paused. Give Textual a beat
        #    for the screen-pop + callback chain.
        await pilot.press("escape")
        await pilot.pause()
        await pilot.pause()
        assert not isinstance(app.screen, PauseScreen), \
            "pause modal didn't dismiss"
        assert not e.paused, "engine stayed paused after escape"

        app.save_screenshot(str(OUT / "playtest.PASS.svg"))
        await pilot.press("q")
        await pilot.pause()


def main() -> int:
    try:
        asyncio.run(_run())
    except AssertionError as exc:
        print(f"  \033[31m✗\033[0m playtest failed: {exc}")
        traceback.print_exc()
        return 1
    except Exception as exc:  # pragma: no cover — surfaced for visibility
        print(f"  \033[31m✗\033[0m playtest crashed: {type(exc).__name__}: {exc}")
        traceback.print_exc()
        return 1
    print("  \033[32m✓\033[0m playtest: boot → move → fire → kill → pause → quit")
    return 0


if __name__ == "__main__":
    sys.exit(main())
