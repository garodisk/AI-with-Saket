"""The `saket` command."""

import argparse
import os
import sys
from collections.abc import Sequence
from datetime import UTC, datetime
from enum import StrEnum

from saket_os.credentials import find_credential, local_environment, source_for
from saket_os.editions import edition_for
from saket_os.errors import OwnerError
from saket_os.safe_log import Event, log, log_error
from saket_os.settings import Job, load_provider_settings


class CredentialState(StrEnum):
    READY = "ready"
    MISSING = "missing"


def show_edition(_options: argparse.Namespace) -> int:
    edition = edition_for(datetime.now(UTC))
    log(Event.EDITION, monday=edition.monday, scheduled_start=edition.scheduled_start)
    return 0


def show_jobs(options: argparse.Namespace) -> int:
    """Checks the credential of each chosen job, and of no other."""
    settings = load_provider_settings()
    environment = local_environment(os.environ)
    problems: list[OwnerError] = []
    for job in options.jobs or list(settings.jobs):
        chosen = settings.for_job(job)
        state = CredentialState.READY
        try:
            find_credential(chosen, environment)
        except OwnerError as problem:
            state = CredentialState.MISSING
            problems.append(problem)
        log(
            Event.JOB,
            name=job,
            provider=chosen.provider,
            auth=chosen.auth,
            setting=source_for(chosen).setting,
            credential=state,
        )
    for problem in problems:
        log_error(problem)
    return 1 if problems else 0


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(prog="saket", description="The system behind AI with Saket")
    commands = root.add_subparsers(required=True)

    edition = commands.add_parser("edition", help="show this week's edition")
    edition.set_defaults(run=show_edition)

    jobs = commands.add_parser("jobs", help="show each job's provider and check its credential")
    jobs.add_argument("jobs", nargs="*", type=Job, help="only these jobs, such as: write")
    jobs.set_defaults(run=show_jobs)
    return root


def main(arguments: Sequence[str] | None = None) -> int:
    options = parser().parse_args(arguments)
    try:
        return options.run(options)
    except Exception as error:
        log_error(error)
        return 1


if __name__ == "__main__":
    sys.exit(main())
