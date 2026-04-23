"""Entry point — `python missile_command.py`."""
from __future__ import annotations

import argparse

from missile_command_tui.app import run


def main() -> None:
    p = argparse.ArgumentParser(prog="missile-command-tui")
    p.parse_args()
    run()


if __name__ == "__main__":
    main()
