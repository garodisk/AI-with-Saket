"""`saket research …`"""

import argparse
from datetime import timedelta
from pathlib import Path

from saket_os.asking import instructions
from saket_os.editions import NEW_YORK, edition_for
from saket_os.errors import OwnerError
from saket_os.evidence import SourceKind
from saket_os.inbox.folder import Kind
from saket_os.inbox.settings import load_inbox_settings
from saket_os.research.additions import add_x, to_drive
from saket_os.research.collect import collect, collected_between
from saket_os.research.edition import (
    Manifest,
    Outcome,
    report_failure,
    revision_name,
    run_edition,
    window,
)
from saket_os.research.estimate import estimate
from saket_os.research.instagram import day_in, names, posts_in, save_export
from saket_os.research.reports import day_of, wanted, words_in, words_of
from saket_os.research.settings import SourceSettings, load_research_settings, load_sources
from saket_os.research.shortlist import shortlist
from saket_os.research.x_discovery import best_posts, discover, forget_old, numbers_line
from saket_os.research.youtube import ChosenVideos
from saket_os.safe_log import Event, log, show_private
from saket_os.settings import RunMode, load_provider_settings
from saket_os.spending import load_spending_settings, show_accounts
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

    latest = actions.add_parser("latest", help="show what is new, without any model")
    add_mode(latest)
    latest.add_argument("--hours", type=int, default=48)
    latest.add_argument("--most", type=int, default=60, help="headlines to show")
    latest.set_defaults(run=show_latest)

    prompt = actions.add_parser(
        "instagram-prompt", help="show a request to paste into a tool that can search Instagram"
    )
    prompt.set_defaults(run=show_instagram_prompt)

    look = actions.add_parser(
        "instagram-look", help="show what is in the folder that Muse saves its reports to"
    )
    add_mode(look)
    look.set_defaults(run=look_at_reports)

    bring = actions.add_parser(
        "instagram-import", help="give an edition a report that is on this computer"
    )
    add_mode(bring)
    bring.add_argument("file", type=Path)
    bring.set_defaults(run=import_report)

    later = actions.add_parser("add-x", help="put posts from X in an edition that is finished")
    add_mode(later)
    later.add_argument("--edition", help="its name. The newest one if left out")
    later.set_defaults(run=run_add_x)

    before = actions.add_parser("estimate", help="show what the next edition may cost")
    add_mode(before)
    before.set_defaults(run=show_estimate)

    drive = actions.add_parser(
        "to-drive", help="copy a finished practice edition to Drive, and send its alert"
    )
    drive.add_argument("edition", help="the name of its folder, such as 2026-12-28")
    drive.set_defaults(run=run_to_drive)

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


def show_latest(options: argparse.Namespace) -> int:
    """Reads the feeds now. What it finds is saved for the week's edition too."""
    if not 1 <= options.hours <= 24 * 7:
        raise OwnerError("--hours goes from 1 to 168")
    workspace, settings, sources = (
        open_workspace(options.mode),
        load_research_settings(),
        load_sources(),
    )
    now = workspace.now()
    since = now - timedelta(hours=options.hours)
    fresh = collect(workspace.web, workspace.store, sources.feeds, since, now, move_on=False)
    items = collected_between(workspace.store, since, now, now)
    videos = ChosenVideos(ids=[item.id for item in items if item.kind is SourceKind.VIDEO])
    for item in shortlist(items, sources.feeds, videos, settings, options.most):
        day = f"{item.published.astimezone(NEW_YORK):%a %H:%M}"
        show_private(f"{day}  {item.kind.value}  {item.publisher}: {item.title}\n    {item.url}")
    log(Event.COLLECTION, headlines=len(items), feeds_read=fresh.feeds_read, gaps=len(fresh.gaps))
    return 0


def show_instagram_prompt(_options: argparse.Namespace) -> int:
    show_private(instructions("instagram_export", **names(load_sources().instagram)))
    return 0


def look_at_reports(options: argparse.Namespace) -> int:
    """Opens the reports to count what is in them. Saves nothing and asks no model."""
    workspace, settings = open_workspace(options.mode), load_inbox_settings()
    folder = workspace.open_reports()
    if folder is None:
        raise OwnerError("There is no folder to look in. See SAKET_RESEARCH_FOLDER in .env.example")
    items = folder.items()
    chosen = {item.place for item in wanted(items, workspace.now(), settings)}
    for item in items:
        posts = 0
        if item.kind is Kind.CREATORS:
            posts = posts_in(words_of(folder, item, settings))
        use = "for an edition" if item.place in chosen else "left alone"
        show_private(f"{item.name}  ({item.mime})  day {day_of(item)}  {posts} posts  {use}")
    log(Event.REPORTS, files=len(items), for_an_edition=len(chosen))
    return 0


def import_report(options: argparse.Namespace) -> int:
    workspace, file = open_workspace(options.mode), options.file.expanduser()
    if not file.is_file():
        raise OwnerError("That file isn't on this computer")
    text = words_in(file, load_inbox_settings())
    now = workspace.now()
    day = day_in(file.name) or now.astimezone(NEW_YORK).date()
    new = save_export(workspace.store, text, day, now)
    log(Event.REPORTS, files=1, new=int(new), posts=posts_in(text))
    return 0


def run_add_x(options: argparse.Namespace) -> int:
    workspace = open_workspace(options.mode)
    manifest, claims = add_x(workspace, load_research_settings(), load_sources(), options.edition)
    outcome = Outcome.LATE_ADDITIONS if claims else Outcome.ALREADY_DELIVERED
    _log(outcome, manifest)
    show_accounts([account for account in workspace.accounts() if account.spent])
    return 0


def run_to_drive(options: argparse.Namespace) -> int:
    practice = open_workspace(RunMode.DRY_RUN).store
    workspace = open_workspace(RunMode.PRODUCTION)
    manifest = to_drive(
        practice, workspace, load_research_settings(), load_sources(), options.edition
    )
    _log(Outcome.DELIVERED, manifest)
    return 0


def show_estimate(options: argparse.Namespace) -> int:
    show_private(
        estimate(
            open_workspace(options.mode),
            load_research_settings(),
            load_sources(),
            load_provider_settings(),
            load_spending_settings(),
        )
    )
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
