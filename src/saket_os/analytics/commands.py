"""`saket analytics …`"""

import argparse
import re
from collections.abc import Callable
from datetime import datetime, timedelta

from pydantic import Field

from saket_os.alerts import AlertRecord, send_once
from saket_os.analytics.experiments import (
    accept_experiment,
    described,
    is_due,
    propose,
    stop_experiment,
)
from saket_os.analytics.report import Report
from saket_os.analytics.results import (
    FROM_BUFFER,
    add_by_hand,
    collect,
    every_track,
    load_results,
)
from saket_os.analytics.settings import AnalyticsSettings, load_analytics_settings
from saket_os.editions import Edition, edition_for
from saket_os.evidence import Record
from saket_os.options import add_mode
from saket_os.research.versions import missing_edition
from saket_os.safe_log import Event, OwnersName, PublicId, log, log_error, show_private
from saket_os.settings import Job
from saket_os.store import load, save
from saket_os.workspace import Workspace, open_workspace

ALERTS = "analytics/alerts.json"


class AlertLog(Record):
    alerts: dict[str, AlertRecord] = Field(default_factory=dict)


def add_commands(commands: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    analytics = commands.add_parser("analytics", help="results, a weekly report and experiments")
    actions = analytics.add_subparsers(required=True)

    def action(name: str, text: str, run: object) -> argparse.ArgumentParser:
        command = actions.add_parser(name, help=text)
        add_mode(command)
        command.set_defaults(run=run)
        return command

    action("run", "the daily run: read results, and make a report that is due", run_daily)
    action("collect", "read the results of recent posts", run_collect)
    add = action("add", "enter the numbers of a post made by hand", run_add)
    add.add_argument("post", help="its name, from `saket publish list`")
    add.add_argument("numbers", nargs="+", type=number, help="such as impressions=900")
    action("report", "print this week's report as it stands now", run_report)
    yes = action("accept", "let an experiment shape the next ideas", run_accept)
    yes.add_argument("experiment", help="such as e-2026-12-27, from the report")
    no = action("stop", "end an experiment, or decline a proposal", run_stop)
    no.add_argument("experiment")


def number(text: str) -> tuple[str, float]:
    found = re.fullmatch(r"([A-Za-z]{1,30})=(\d+(?:\.\d+)?)", text)
    if not found:
        raise argparse.ArgumentTypeError("write it as impressions=900")
    return found[1], float(found[2])


def due_week(now: datetime, settings: AnalyticsSettings) -> Edition:
    """The newest week whose report should exist: this one from Sunday evening on."""
    week = edition_for(now)
    sunday = Edition(week.monday + timedelta(days=6)).scheduled_start(settings.report_time)
    return week if now >= sunday else Edition(week.monday - timedelta(days=7))


def report_path(week: Edition) -> str:
    return f"analytics/{week.id}/report.md"


def report_of(
    workspace: Workspace, settings: AnalyticsSettings, week: Edition, expected: datetime
) -> Report:
    collected = load_results(workspace.store, FROM_BUFFER).collected
    tracks = every_track(workspace.store)
    return Report(week, workspace.now(), tracks, settings, collected, expected)


def make_report(workspace: Workspace, settings: AnalyticsSettings, report: Report) -> None:
    store, now, week = workspace.store, workspace.now(), report.week
    facts, note = report.facts(), ""
    if report.measured and is_due(store, settings, week, now):
        try:
            made = propose(workspace.provider(Job.WRITE), store, facts, week, now)
        except Exception as error:  # the report matters more than the proposal
            log_error(error)
            made = None
        if made is None:
            note = "\nA new experiment was due, but none could be made this time.\n"
    store.write(report_path(week), f"{facts}\n{described(store)}{note}".encode())
    log(
        Event.ANALYTICS,
        week=week.monday,
        measured=report.measured,
        proposal_failed=bool(note),
    )


def _alerted(workspace: Workspace) -> AlertLog:
    return load(workspace.store, ALERTS, AlertLog) or AlertLog()


def _alert_once(workspace: Workspace, name: str, subject: str, body: str) -> None:
    saved = _alerted(workspace)

    def remember(record: AlertRecord | None) -> None:
        saved.alerts = {key: value for key, value in saved.alerts.items() if key != name}
        if record:
            saved.alerts[name] = record
        save(workspace.store, ALERTS, saved)

    send_once(workspace.alerts, subject, body, saved.alerts.get(name), remember, workspace.now())


def _watch_the_schedule(workspace: Workspace) -> None:
    if missing := missing_edition(workspace):
        _alert_once(
            workspace,
            f"edition-{missing.id}",
            f"Research edition {missing.id} hasn't arrived",
            "Open Actions, Research on GitHub and start it by hand. docs/USER_GUIDE.md has more.",
        )
        log(Event.ANALYTICS, edition_missing=missing.monday)


def _collect(workspace: Workspace, settings: AnalyticsSettings) -> None:
    results = collect(workspace, settings)
    log(
        Event.ANALYTICS,
        posts=len(results.tracks),
        measured=sum(bool(track.seen) for track in results.tracks),
    )


def _report_if_due(
    workspace: Workspace, settings: AnalyticsSettings, run_started: datetime
) -> None:
    week = due_week(workspace.now(), settings)
    if workspace.store.read(report_path(week)) is None:
        report = report_of(workspace, settings, week, expected=run_started)
        if not report.recent:
            return  # nothing was published in the weeks it covers
        make_report(workspace, settings, report)
    _alert_once(
        workspace,
        f"report-{week.id}",
        f"Weekly report {week.id} is ready",
        f"It is here: {workspace.store.link(f'analytics/{week.id}')}",
    )


def run_daily(options: argparse.Namespace) -> int:
    """Each part runs even if another one fails."""
    workspace, settings = open_workspace(options.mode), load_analytics_settings()
    started = workspace.now()
    parts: list[Callable[[], None]] = [
        lambda: _watch_the_schedule(workspace),
        lambda: _collect(workspace, settings),
        lambda: _report_if_due(workspace, settings, started),
    ]
    failed = 0
    for part in parts:
        try:
            part()
        except Exception as error:
            log_error(error)
            failed += 1
    log(Event.ANALYTICS, failed=failed)
    return 1 if failed else 0


def run_collect(options: argparse.Namespace) -> int:
    _collect(open_workspace(options.mode), load_analytics_settings())
    return 0


def run_add(options: argparse.Namespace) -> int:
    track, age = add_by_hand(
        open_workspace(options.mode),
        load_analytics_settings(),
        options.post,
        dict(options.numbers),
    )
    log(Event.ANALYTICS, post=OwnersName(track.id), age=age, numbers=len(options.numbers))
    return 0


def run_report(options: argparse.Namespace) -> int:
    """Only shows. The daily run is the one that writes reports and proposals."""
    workspace, settings = open_workspace(options.mode), load_analytics_settings()
    now = workspace.now()
    a_day_and_a_bit_ago = now - timedelta(hours=36)
    report = report_of(workspace, settings, edition_for(now), expected=a_day_and_a_bit_ago)
    show_private(f"{report.facts()}\n{described(workspace.store)}")
    return 0


def run_accept(options: argparse.Namespace) -> int:
    workspace = open_workspace(options.mode)
    accept_experiment(workspace.store, options.experiment, workspace.now())
    log(Event.ANALYTICS, accepted=PublicId(options.experiment))
    return 0


def run_stop(options: argparse.Namespace) -> int:
    stop_experiment(open_workspace(options.mode).store, options.experiment)
    log(Event.ANALYTICS, stopped=PublicId(options.experiment))
    return 0
