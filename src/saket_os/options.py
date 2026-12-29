"""What every command has in common."""

import argparse

from saket_os.settings import RunMode


def add_mode(command: argparse.ArgumentParser) -> None:
    command.add_argument(
        "--mode",
        type=RunMode,
        default=RunMode.OFFLINE,
        choices=list(RunMode),
        help="offline uses made-up data (the default), dry-run doesn't deliver, production does",
    )
