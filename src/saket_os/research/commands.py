"""`saket research …`"""

import argparse

from saket_os.asking import instructions
from saket_os.editions import edition_for
from saket_os.errors import OwnerError
from saket_os.research.collect import collect
from saket_os.research.edition import (
    Manifest,
    Outcome,
    report_failure,
    revision_name,
    run_edition,
    window,
)
from saket_os.research.instagram import names
from saket_os.research.settings import SourceSettings, load_research_settings, load_sources
from saket_os.research.x_discovery import best_posts, discover, forget_old, numbers_line
from saket_os.safe_log import Event, log, show_private
from saket_os.settings import RunMode
from saket_os.spending import show_accounts
from saket_os.workspace import Workspace, open_workspace


def add_commands(commands: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    research = commands.add_parser("research", help="the weekly research edition")
    actions = research.add_subparsers(required=True)

    run = actions.add_parser("run", help="make this week's edition, or finish it")
    add_mode(run)
    run.add_argument("--scheduled", action="store_true", help="cover the week up to Monday 21:00")
    run.add_argument("--last-try", action="store_true", help="send an alert if this run fails")
    run.add_argument("--new-revision", action="store_true", help="make this week's edition again")
    run.set_defaults(run=run_research)

    daily = actions.add_parser("collect", help="save new headlines, without any model")
    add_mode(daily)
    daily.set_defaults(run=run_collection)

    prompt = actions.add_parser(
        "instagram-prompt", help="show a request to paste into a tool that can search Instagram"
    )
    prompt.set_defaults(run=show_instagram_prompt)

    x = actions.add_parser("x", help="search X now, and show the best posts at this computer")
    add_mode(x)
    x.add_argument("--searches", type=int, default=0, help="the most searches to pay for")
    x.set_defaults(run=run_x)


def add_mode(command: argparse.ArgumentParser) -> None:
    command.add_argument(
        "--mode",
        type=RunMode,
        default=RunMode.OFFLINE,
        choices=list(RunMode),
        help="offline uses made-up data (the default), dry-run doesn't deliver, production does",
    )


def run_research(options: argparse.Namespace) -> int:
    workspace = open_workspace(options.mode)
    edition = edition_for(workspace.now())
    try:
        outcome, manifest = run_edition(
            workspace,
            load_research_settings(),
            load_sources(),
            scheduled=options.scheduled,
            revision=options.new_revision,
        )
    except Exception as error:
        if options.last_try:
            name = revision_name(workspace, edition) if options.new_revision else edition.id
            report_failure(workspace, name, _reason(error))
        raise
    _log(outcome, manifest)
    show_accounts([account for account in workspace.accounts() if account.spent])
    if outcome is Outcome.NO_EVIDENCE:
        if options.last_try or not options.scheduled:
            report_failure(
                workspace, manifest.edition, "No claim could be supported, so there is no edition."
            )
        return 1
    return 0


def _reason(error: Exception) -> str:
    known = str(error) if isinstance(error, OwnerError) else type(error).__name__
    return f"The run stopped: {known}."


def _log(outcome: Outcome, manifest: Manifest) -> None:
    log(
        Event.EDITION,
        outcome=outcome,
        headlines=manifest.headlines,
        events=manifest.events,
        claims=manifest.claims,
        claims_dropped=manifest.claims_dropped,
        gaps=len(manifest.gaps),
        files=len(manifest.files),
        kept_edits=len(manifest.kept_edits),
        runs=manifest.runs,
        minutes=manifest.minutes,
        calls=sum(line.calls for line in manifest.usage.values()),
        cost_usd=sum(line.cost_usd for line in manifest.usage.values()),
    )


def run_collection(options: argparse.Namespace) -> int:
    workspace = open_workspace(options.mode)
    settings, sources = load_research_settings(), load_sources()
    since, _until = window(workspace, edition_for(workspace.now()), settings, scheduled=False)
    found = collect(workspace.web, workspace.store, sources.feeds, since, workspace.now())
    log(
        Event.COLLECTION,
        headlines=len(found.items),
        feeds=len(sources.feeds),
        feeds_read=found.feeds_read,
        gaps=len(found.gaps),
    )
    if not settings.use.x:
        forget_old(workspace.store, workspace.now())
    elif workspace.mode is not RunMode.DRY_RUN:  # it costs money, and a practice run asks for it
        search_x(workspace, sources, settings.x.searches_per_collection)
    return 0 if found.feeds_read else 1


def show_instagram_prompt(_options: argparse.Namespace) -> int:
    show_private(instructions("instagram_export", **names(load_sources().instagram)))
    return 0


def search_x(workspace: Workspace, sources: SourceSettings, most: int) -> None:
    done = discover(workspace.x, workspace.store, sources.x, workspace.now(), most)
    log(Event.X, searches=done.searches, posts_read=done.posts_read, gaps=len(done.gaps))


def run_x(options: argparse.Namespace) -> int:
    """With no searches, it only shows what was already found, which costs nothing."""
    workspace = open_workspace(options.mode)
    settings, sources = load_research_settings(), load_sources()
    if options.searches > 0:
        search_x(workspace, sources, options.searches)
    since, until = window(workspace, edition_for(workspace.now()), settings, scheduled=False)
    best = best_posts(workspace.store, sources.x, settings.x, since, until)
    for item in best:
        post = item.post
        where = "all of X" if item.from_open_search else "listed account"
        parts = ", ".join(f"{name} {value:.2f}" for name, value in item.parts.items())
        show_private(
            f"\n{item.score}  {post.url}  ({where})\n{post.text[:280]}\n"
            f"{numbers_line(post.numbers, post.observed)}\nOur score: {parts}"
        )
    return 0
