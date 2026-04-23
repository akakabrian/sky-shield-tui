"""Modal screens — help, pause, game-over.

Per the tui-game-build skill: priority=True App bindings (movement
arrows, fire) beat ModalScreen bindings. We stick to non-conflicting
keys inside modals (`q`, `n`, `escape`, letters).
"""
from __future__ import annotations

from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Vertical
from textual.screen import ModalScreen
from textual.widgets import Static


HELP_TEXT = (
    "[bold rgb(240,200,100)]MISSILE COMMAND — terminal edition[/]\n\n"
    "[bold]Goal[/]  defend your 6 cities from the ICBM onslaught.\n"
    "       All cities lost = game over.\n\n"
    "[bold]Keys[/]\n"
    "  ← → ↑ ↓ or hjkl   move crosshair\n"
    "  space / f         fire ABM at crosshair\n"
    "  mouse click       move crosshair & fire\n"
    "  p / escape        pause\n"
    "  n                 new game (at GAME OVER)\n"
    "  s                 toggle synth sounds\n"
    "  ?                 toggle this help\n"
    "  q                 quit\n\n"
    "[bold]Scoring[/]\n"
    "  ICBM shot down        25 × wave\n"
    "  City surviving wave   25 × wave × remaining cities\n"
    "  Ammo remaining wave    5 × wave × remaining ammo\n\n"
    "[bold]Wave escalation[/]  Wave 3 adds [rgb(240,180,40)]MIRV[/] "
    "splitters.\n"
    "Wave 5 adds [rgb(240,120,200)]smart bombs[/] that dodge.\n"
    "Everything speeds up.\n\n"
    "[bold]Cascades[/]  any ICBM caught in a growing blast blows up "
    "AND spawns a new explosion — chain reactions are how you survive.\n\n"
    "[dim]press any key to dismiss[/]"
)


class HelpScreen(ModalScreen[None]):
    """Help overlay — any key dismisses."""

    BINDINGS = [
        Binding("escape", "close", "close"),
        Binding("q", "close", "close"),
        Binding("question_mark", "close", "close"),
    ]

    def compose(self) -> ComposeResult:
        with Vertical(id="help-body"):
            yield Static(HELP_TEXT, id="help-content")

    def on_key(self, event) -> None:
        # Consume the event so it doesn't bubble up to App-level bindings
        # (e.g. `escape` → action_pause) after dismissal.
        event.stop()
        event.prevent_default()
        self.dismiss(None)

    def action_close(self) -> None:
        self.dismiss(None)


class PauseScreen(ModalScreen[None]):
    """Pause — dismiss on any key."""

    BINDINGS = [
        Binding("p", "close", "resume"),
        Binding("escape", "close", "resume"),
        Binding("space", "close", "resume"),
    ]

    def compose(self) -> ComposeResult:
        with Vertical(id="pause-body"):
            yield Static(
                "[bold rgb(240,200,100)]— PAUSED —[/]\n\n"
                "[dim]any key to resume[/]",
                id="pause-content",
            )

    def on_key(self, event) -> None:
        # Consume the event so it doesn't bubble up and re-trigger
        # action_pause / action_fire on the App right after dismissal.
        event.stop()
        event.prevent_default()
        self.dismiss(None)

    def action_close(self) -> None:
        self.dismiss(None)


class GameOverScreen(ModalScreen[str]):
    """Game over — explicit `n` = new game, `q` = quit.

    Returns a string: "new" or "quit"."""

    BINDINGS = [
        Binding("n", "new_game", "new game"),
        Binding("q", "quit_game", "quit"),
        Binding("escape", "quit_game", "quit"),
    ]

    def __init__(self, score: int, high_score: int, wave: int,
                 reason: str, new_record: bool) -> None:
        super().__init__()
        self._score = score
        self._high = high_score
        self._wave = wave
        self._reason = reason
        self._new_record = new_record

    def compose(self) -> ComposeResult:
        record = (" [bold rgb(255,240,120)]NEW HIGH SCORE![/]\n"
                  if self._new_record else "\n")
        with Vertical(id="gameover-body"):
            yield Static(
                f"[bold rgb(240,90,90)]THE END[/]\n"
                f"[dim]{self._reason}[/]\n\n"
                f"Wave reached: [bold rgb(120,210,230)]{self._wave}[/]\n"
                f"Final score:  [bold rgb(240,200,100)]{self._score:,}[/]\n"
                f"High score:   [bold rgb(240,200,100)]{self._high:,}[/]\n"
                f"{record}\n"
                f"press [bold]n[/] for a new game · [bold]q[/] to quit",
                id="gameover-content",
            )

    def action_new_game(self) -> None:
        self.dismiss("new")

    def action_quit_game(self) -> None:
        self.dismiss("quit")
