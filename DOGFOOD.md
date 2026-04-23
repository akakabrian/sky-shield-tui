# DOGFOOD — missile-command-tui

_Session: 2026-04-23T12:41:14, driver: pty, duration: 3.0 min_

**PASS** — ran for 2.0m, captured 27 snap(s), 2 milestone(s), 0 blocker(s), 0 major(s).

## Summary

Ran a rule-based exploratory session via `pty` driver. Found no findings worth flagging. Game reached 157 unique state snapshots. Captured 2 milestone shot(s); top candidates promoted to `screenshots/candidates/`.

## Findings

### Blockers

_None._

### Majors

_None._

### Minors

_None._

### Nits

_None._

### UX (feel-better-ifs)

_None._

## Coverage

- Driver backend: `pty`
- Keys pressed: 913 (unique: 58)
- State samples: 167 (unique: 157)
- Score samples: 84
- Milestones captured: 2
- Phase durations (s): A=81.2, B=21.8, C=18.0
- Snapshots: `/home/brian/AI/projects/tui-dogfood/reports/snaps/missile-command-tui-20260423-123911`

Unique keys exercised: +, ,, -, ., /, 0, 1, 2, 3, 4, 5, :, ;, =, ?, H, R, [, ], a, b, backspace, c, ctrl+l, d, delete, down, end, enter, escape, f1, f2, h, home, j, k, l, left, m, n ...

## Milestones

| Event | t (s) | Interest | File | Note |
|---|---|---|---|---|
| first_input | 0.5 | 0.0 | `missile-command-tui-20260423-123911/milestones/first_input.txt` | key=right |
| first_score_gain | 20.1 | 0.0 | `missile-command-tui-20260423-123911/milestones/first_score_gain.txt` | 0 → 25 |
