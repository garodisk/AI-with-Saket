"""The `saket` command."""

import argparse
import logging
import sys
from collections.abc import Sequence
from datetime import UTC, datetime

from saket_os import backup, cloud, costs, setup_check
from saket_os.analytics import commands as analytics
from saket_os.drafts import commands as drafts
from saket_os.editions import edition_for
from saket_os.feedback import commands as feedback
from saket_os.google import commands as google
from saket_os.inbox import commands as inbox
from saket_os.inbox import photos_commands as photos
from saket_os.newsletter import commands as newsletter
from saket_os.preferences import commands as preferences
from saket_os.publishing import commands as publishing
from saket_os.research import commands as research
from saket_os.research.settings import load_research_settings
from saket_os.safe_log import Event, log, log_error
from saket_os.spending import Account, load_spending_settings
from saket_os.usage import METER
from saket_os.video import commands as video
from saket_os.visuals import commands as visuals


def show_edition(_options: argparse.Namespace) -> int:
    edition = edition_for(datetime.now(UTC))
    start = edition.scheduled_start(load_research_settings().schedule.monday_start)
    log(Event.EDITION, monday=edition.monday, scheduled_start=start)
    return 0


def write_down(finished: bool) -> None:
    """Keeps what this run used. A run isn't worth less because its record couldn't be saved."""
    try:
        record, books, now = METER.finish(finished), METER.store, METER.now()
        if record and books and record.workflow == "research run":
            limits = load_spending_settings()
            accounts = [Account(n, limits, books, METER.now) for n in limits.monthly_usd]
            costs.save_summaries(books, accounts, now)
    except Exception as error:
        log_error(error)


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(prog="saket", description="The system behind AI with Saket")
    commands = root.add_subparsers(required=True)

    edition = commands.add_parser("edition", help="show this week's edition")
    edition.set_defaults(run=show_edition)

    setup_check.add_command(commands)
    costs.add_command(commands, research.add_mode)
    google.add_commands(commands)
    research.add_commands(commands)
    drafts.add_commands(commands)
    newsletter.add_commands(commands)
    inbox.add_commands(commands)
    photos.add_commands(commands)
    visuals.add_commands(commands)
    video.add_commands(commands)
    publishing.add_commands(commands)
    analytics.add_commands(commands)
    preferences.add_commands(commands, research.add_mode)
    feedback.add_commands(commands)
    backup.add_commands(commands)
    cloud.add_commands(commands, parser)
    return root


def main(arguments: Sequence[str] | None = None) -> int:
    options = parser().parse_args(arguments)
    # Libraries log what they read, and these logs can be public.
    logging.disable(logging.CRITICAL)
    if options.run is cloud.run_asked and cloud.on_github():
        try:
            return cloud.run_on_github(main, parser)
        except Exception as error:
            log_error(error)
            return 1
    METER.begin(costs.workflow_name(arguments if arguments is not None else sys.argv[1:]))
    finished = False
    try:
        code = options.run(options)
        finished = True
        return code
    except Exception as error:
        log_error(error)
        return 1
    finally:
        write_down(finished)


if __name__ == "__main__":
    sys.exit(main())
