"""Glyphs + pre-parsed styles for missile-command-tui.

Palette leans on the arcade's vector-on-black look: near-black background,
cyan cities, green bases, red incoming, yellow ABM trails, hot-orange
explosions, pulsing yellow crosshair.
"""
from __future__ import annotations

from rich.style import Style


# Sky background — not quite black.
FIELD_BG = Style.parse("on rgb(6,6,14)")
FIELD_BG_BLANK = " "

# Sparse starfield (prime-hash, ~0.3%).
STAR_STYLE = Style.parse("rgb(70,70,100)")
STAR_GLYPH = "·"

# Ground — thin dark-green line at y=GROUND_Y+1 (if we render it).
GROUND_STYLE = Style.parse("bold rgb(90,140,90)")
GROUND_GLYPH = "▁"

# Cities — cyan silhouette. 3-wide draw (left/centre/right).
CITY_STYLE = Style.parse("bold rgb(100,200,230)")
CITY_SPRITE = ("▟", "█", "▙")      # drawn at x-1, x, x+1
CITY_DEAD_STYLE = Style.parse("rgb(90,60,50)")
CITY_DEAD_SPRITE = ("▖", "▂", "▗")

# Bases — green bunker.
BASE_STYLE = Style.parse("bold rgb(90,220,120)")
BASE_SPRITE = ("▙", "█", "▟")
BASE_DEAD_STYLE = Style.parse("rgb(80,60,60)")
BASE_DEAD_SPRITE = ("▖", "▂", "▗")
# Ammo rack dot — small drawn above a base's centre when ammo > 0.
BASE_AMMO_STYLE = Style.parse("bold rgb(140,240,160)")
BASE_AMMO_GLYPH = "▲"

# ICBM — hot red. Trail a dimmer red.
ICBM_STYLE = Style.parse("bold rgb(240,80,80)")
ICBM_GLYPH = "▼"                 # falling tip
ICBM_TRAIL_STYLE = Style.parse("rgb(150,40,40)")
ICBM_TRAIL_GLYPH = "│"

# MIRV parent — orange marker so it's visibly different.
MIRV_STYLE = Style.parse("bold rgb(240,180,40)")
MIRV_GLYPH = "◆"
MIRV_TRAIL_STYLE = Style.parse("rgb(170,110,40)")

# Warhead after MIRV split — magenta so cascades read clearly.
WARHEAD_STYLE = Style.parse("bold rgb(230,120,220)")
WARHEAD_GLYPH = "▼"
WARHEAD_TRAIL_STYLE = Style.parse("rgb(150,80,140)")

# Smart bomb — cyan-pink, wigglier.
SMART_STYLE = Style.parse("bold rgb(240,120,200)")
SMART_GLYPH = "♦"
SMART_TRAIL_STYLE = Style.parse("rgb(150,80,130)")

# ABM — bright yellow trail, bluish head.
ABM_STYLE = Style.parse("bold rgb(150,220,255)")
ABM_GLYPH = "▲"                  # rising tip
ABM_TRAIL_STYLE = Style.parse("rgb(240,240,140)")
ABM_TRAIL_GLYPH = "│"

# Explosions — gradient of hot colours. Indexed by growth phase.
# We'll pick style + glyph based on (radius, age, frame).
EXPLOSION_STYLES = (
    Style.parse("bold rgb(255,240,120)"),   # small/new — yellow
    Style.parse("bold rgb(255,180,60)"),    # growing — orange
    Style.parse("bold rgb(255,120,60)"),    # peak — hot orange
    Style.parse("bold rgb(220,80,60)"),     # fading — red
    Style.parse("rgb(170,60,50)"),          # dim final flicker
)
# Filled-ring glyphs used for the explosion ring outline.
EXPLOSION_GLYPHS = ("∘", "○", "◌", "◍", "◉", "●")
# Centre glyphs (brightest cell, at (ex, ey)).
EXPLOSION_CORE_GLYPHS = ("*", "✦", "✸", "✷", "✵")

# Crosshair — bright yellow; blinks via bright/dim alternate styles.
CROSSHAIR_STYLE = Style.parse("bold rgb(255,240,120)")
CROSSHAIR_DIM_STYLE = Style.parse("rgb(200,180,80)")
# The 5 glyphs placed at cursor_x, cursor_y and the 4 cardinal neighbours.
CROSSHAIR_CENTRE = "+"
CROSSHAIR_TICK = "·"

# "Out of ammo" flash style — for the base indicators when depleted.
EMPTY_BASE_STYLE = Style.parse("rgb(120,120,120)")


def star_at(x: int, y: int) -> bool:
    """Deterministic sparse-star density via prime hash. ~0.3%."""
    return (x * 7 + y * 13 + x * y * 3) % 347 == 0


def explosion_visuals(radius: float, age: int, max_age: int,
                      frame: int) -> tuple[str, Style, str, Style]:
    """Return (ring_glyph, ring_style, core_glyph, core_style) for an
    explosion of the given radius/age/frame."""
    # Style by age bucket.
    if age < 3:
        s_ring = EXPLOSION_STYLES[0]
        s_core = EXPLOSION_STYLES[0]
    elif age < 8:
        s_ring = EXPLOSION_STYLES[1]
        s_core = EXPLOSION_STYLES[0]
    elif age < 12:
        s_ring = EXPLOSION_STYLES[2]
        s_core = EXPLOSION_STYLES[1]
    elif age < 16:
        s_ring = EXPLOSION_STYLES[3]
        s_core = EXPLOSION_STYLES[2]
    else:
        s_ring = EXPLOSION_STYLES[4]
        s_core = EXPLOSION_STYLES[3]
    ring_glyph = EXPLOSION_GLYPHS[(age // 2 + frame) % len(EXPLOSION_GLYPHS)]
    core_glyph = EXPLOSION_CORE_GLYPHS[
        (age // 2 + frame) % len(EXPLOSION_CORE_GLYPHS)
    ]
    return ring_glyph, s_ring, core_glyph, s_core
