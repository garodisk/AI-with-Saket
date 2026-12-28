"""The `saket` command."""

import argparse
import logging
import sys
from collections.abc import Sequence
from datetime import UTC, datetime

from saket_os import setup_check
from saket_os.analytics import commands as analytics
from saket_os.drafts import commands as drafts
from saket_os.editions import edition_for
from saket_os.google import commands as google
from saket_os.inbox import commands as inbox
from saket_os.publishing import commands as publishing
from saket_os.research import commands as research
from saket_os.research.settings import load_research_settings
from saket_os.safe_log import Event, log, log_error
from saket_os.video import commands as video


def show_edition(_options: argparse.Namespace) -> int:
    edition = edition_for(datetime.now(UTC))
    start = edition.scheduled_start(load_research_settings().schedule.monday_start)
    log(Event.EDITION, monday=edition.monday, scheduled_start=start)
    return 0


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(prog="saket", description="The system behind AI with Saket")
    commands = root.add_subparsers(required=True)

    edition = commands.add_parser("edition", help="show this week's edition")
    edition.set_defaults(run=show_edition)

    setup_check.add_command(commands)
    google.add_commands(commands)
    research.add_commands(commands)
    drafts.add_commands(commands)
    inbox.add_commands(commands)
    video.add_commands(commands)
    publishing.add_commands(commands)
    analytics.add_commands(commands)
    return root


def main(arguments: Sequence[str] | None = None) -> int:
    options = parser().parse_args(arguments)
    # Libraries log what they read, and these logs can be public.
    logging.disable(logging.CRITICAL)
    try:
        return options.run(options)
    except Exception as error:
        log_error(error)
        return 1


if __name__ == "__main__":
    sys.exit(main())
