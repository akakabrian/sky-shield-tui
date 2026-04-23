"""RL exposure hooks for missile-command-tui.

State vector (compact float32):
    [0..3]   cursor_x/W, cursor_y/H, wave/10, score/5000
    [4..9]   cities alive (6 flags)
    [10..15] bases: for 3 bases -> (alive_flag, ammo/10)
    [16..17] icbms_in_flight/24, explosions_active/6
    [18..35] up-to-6 nearest ICBMs to crosshair: (rel_x/W, rel_y/H, kind_code)
               kind_code: icbm=0.25, mirv=0.5, warhead=0.75, smart=1.0
    [36..41] up-to-3 ICBMs nearest to any alive city: (rel_x/W, rel_y/H)

Total: 42 floats. <500.

Reward:
    + score_delta / 100.0
    - 2.0 per city destroyed this step
    - 1.0 per base destroyed this step
    - 5.0 on terminal
    - 0.001 per tick
"""
from __future__ import annotations

from typing import TYPE_CHECKING

import math
import numpy as np

if TYPE_CHECKING:  # pragma: no cover
    from .engine import Engine

from .engine import FIELD_W, FIELD_H, GROUND_Y, CITY_SLOTS, BASE_SLOTS


STATE_LEN = 42

KIND_CODE = {"icbm": 0.25, "mirv": 0.5, "warhead": 0.75, "smart": 1.0}


def state_vector(engine: "Engine") -> np.ndarray:
    v = np.zeros(STATE_LEN, dtype=np.float32)
    v[0] = engine.cursor_x / FIELD_W
    v[1] = engine.cursor_y / FIELD_H
    v[2] = engine.wave / 10.0
    v[3] = engine.score / 5000.0

    for i, c in enumerate(engine.cities[:6]):
        v[4 + i] = 1.0 if c.alive else 0.0
    for i, b in enumerate(engine.bases[:3]):
        v[10 + i * 2 + 0] = 0.0 if b.destroyed else 1.0
        v[10 + i * 2 + 1] = b.ammo / 10.0

    v[16] = len(engine.icbms) / 24.0
    v[17] = len(engine.explosions) / 6.0

    # Nearest 6 ICBMs to crosshair.
    cx, cy = engine.cursor_x, engine.cursor_y
    icbms_sorted = sorted(
        engine.icbms,
        key=lambda i: (i.x - cx) ** 2 + (i.y - cy) ** 2,
    )
    for i, icbm in enumerate(icbms_sorted[:6]):
        base = 18 + i * 3
        v[base + 0] = (icbm.x - cx) / FIELD_W
        v[base + 1] = (icbm.y - cy) / FIELD_H
        v[base + 2] = KIND_CODE.get(icbm.kind, 0.25)

    # Nearest 3 ICBMs to any alive city (by y; closer-to-ground = threat).
    threats = sorted(engine.icbms, key=lambda i: -i.y)
    for i, icbm in enumerate(threats[:3]):
        base = 36 + i * 2
        v[base + 0] = icbm.x / FIELD_W
        v[base + 1] = icbm.y / FIELD_H

    return v


def state_vector_len() -> int:
    return STATE_LEN


def compute_reward(prev_score: int, prev_cities: int, prev_bases: int,
                   prev_game_over: bool, engine: "Engine") -> float:
    score_delta = engine.score - prev_score
    r = score_delta / 100.0
    cities_now = sum(1 for c in engine.cities if c.alive)
    bases_now = sum(1 for b in engine.bases if not b.destroyed)
    if cities_now < prev_cities:
        r += -2.0 * (prev_cities - cities_now)
    if bases_now < prev_bases:
        r += -1.0 * (prev_bases - bases_now)
    if engine.game_over and not prev_game_over:
        r += -5.0
    r += -0.001
    return float(r)


def is_terminal(engine: "Engine") -> bool:
    return bool(engine.game_over)
