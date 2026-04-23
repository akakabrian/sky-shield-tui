# missile-command-tui

Terminal **Missile Command** — clean-room Python/Textual tribute to
Atari's 1980 arcade classic. Part of the `~/AI/projects/tui-games/`
batch; structured to match the `tui-game-build` skill.

Defend your 6 cities from a hail of ICBMs. Aim the crosshair, fire
ABMs from your 3 bases, and use cascading chain-reactions to
decimate swarms before they reach the ground. Wave 3 brings MIRV
splitters; wave 5 adds smart bombs that dodge your blasts.

## Quick start

```
make all        # venv + editable install
make run        # play
make test       # QA harness (28 scenarios)
make perf       # hot-path bench
```

## Keys

| key | action |
|---|---|
| `← → ↑ ↓` / `hjkl` | move crosshair |
| `space` / `f` | fire ABM |
| mouse click | move crosshair & fire |
| `p` / `escape` | pause |
| `n` | new game (at GAME OVER) |
| `s` | toggle synth sounds |
| `?` | help overlay |
| `q` | quit |

## Design

See [DECISIONS.md](./DECISIONS.md) for the full rationale —
licensing posture (clean-room, MIT), engine model (pure Python
tick-driven, no SWIG / subprocess), wave curves, MIRV/smart-bomb
difficulty, scoring, and which tui-game-build phases were landed vs
skipped.

## Licensing

MIT — our code is original. `NOTICE` credits the original designer
Dave Theurer and Atari; no commercial assets are bundled.
