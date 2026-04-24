# sky-shield-tui

> Inspired by Missile Command (1980, Atari). Trademarks belong to their respective owners. Unaffiliated fan project.

Defend the cities. Defy the sky.

![Hero](screenshots/hero.svg)
![Gameplay](screenshots/gameplay.svg)

## About
Six cities. Three silos. An endless sky of descending ICBMs. Time your ABM bursts. Catch the MIRVs mid-fork. Pray for the last smart-bomb wave. Clean-room terminal Missile Command — Cold War anxiety, rendered at 24 FPS in ASCII. The end is always nigh.

## Screenshots
![Hero](screenshots/hero.svg)
![Gameplay](screenshots/gameplay.svg)

## Install & Run
```bash
git clone https://github.com/akakabrian/sky-shield-tui
cd sky-shield-tui
make
make run
```

## Controls
<Add controls info from code or existing README>

## Testing
```bash
make test       # QA harness
make playtest   # scripted critical-path run
make perf       # performance baseline
```

## License
MIT

## Built with
- [Textual](https://textual.textualize.io/) — the TUI framework
- [tui-game-build](https://github.com/akakabrian/tui-foundry) — shared build process
