"""Runs one of the program's own commands on GitHub, for an agent or a phone without credentials.

Anyone can read the logs. So the command comes from the event's file and never from an environment
variable, which GitHub would print. What it says goes to the owner by email.
"""

import argparse
import contextlib
import io
import json
import os
import re
import shlex
import subprocess
from collections.abc import Callable, Mapping, Sequence
from decimal import Decimal
from pathlib import Path
from typing import Any

from saket_os.credentials import local_environment
from saket_os.errors import OwnerError, ServiceError
from saket_os.http import Http, bearer
from saket_os.safe_log import Event, PublicId, kept_private, log, log_error, show_private
from saket_os.settings import RunMode
from saket_os.usage import METER, Line
from saket_os.workspace import has_google, open_workspace

type Parser = Callable[[], argparse.ArgumentParser]

WORKFLOW = "operate.yml"
PUBLISHING = "publishing"  # the environment whose reviewer is the owner
API = "https://api.github.com/repos"

# What may be started, by the job that runs it. Each job has only the credentials it needs. The
# weekly edition and the daily results have workflows of their own.
ALLOWED = {
    "content": {
        "research": "refresh versions use pdf",
        "drafts": "create script revise correct list show",
        "newsletter": "make take revise illustrate pack show",
        "visuals": "make ideas draw revise render reword hook look adapt",
        "publish": "prepare list show change check drop pause resume",
        "analytics": "collect report add",
        "preferences": "add list change remove",
        "feedback": "add list",
    },
    "media": {
        "inbox": "run draft list media show retry",
        "video": "new add revise render deliver list show",
        "visuals": "picture",
    },
    "send": {"publish": "send"},  # the only one that lets anything out
}
COSTS_MONEY = ("paid", "approve_usd", "approve_credits")
NAMES_FILES = ("file", "recordings")


def job_for(words: Sequence[str]) -> str:
    for job, areas in ALLOWED.items():
        if len(words) > 1 and words[1] in areas.get(words[0], "").split():
            return job
    raise OwnerError(
        "The cloud doesn't run that command. `saket cloud commands` lists what it does"
    )


def checked(words: Sequence[str], parser: Parser) -> list[str]:
    """The command as it will run. A mistake is found here, before anything starts."""
    job_for(words)
    full = [*words, "--mode", RunMode.PRODUCTION.value]
    if any(word.startswith("--mod") for word in words):
        raise OwnerError("Leave out --mode. The cloud always works on the real thing")
    try:
        # A parser repeats the words it didn't understand, and they may be private.
        with contextlib.redirect_stderr(io.StringIO()), contextlib.redirect_stdout(io.StringIO()):
            options = vars(parser().parse_args(full))
    except SystemExit:
        raise OwnerError("That command has a mistake. Try it with --help first") from None
    if any(options.get(name) for name in COSTS_MONEY):
        raise OwnerError("Nothing that costs money can be started in the cloud")
    if job_for(words) == "send" and not (options.get("post") and options.get("code")):
        raise OwnerError("Name one post and its code, so that your yes is for that post only")
    for name in NAMES_FILES:
        given = options.get(name) or []
        for file in map(str, given if isinstance(given, list) else [given]):
            if "/" in file or Path(file).exists():
                raise OwnerError("The cloud takes files by their name in the inbox")
    return full


def add_commands(
    commands: "argparse._SubParsersAction[argparse.ArgumentParser]", parser: Parser
) -> None:
    cloud = commands.add_parser("cloud", help="start a command on GitHub, with this computer off")
    actions = cloud.add_subparsers(required=True)
    where = actions.add_parser("where", help="say whether commands can run here")
    where.set_defaults(run=run_where)
    listed = actions.add_parser("commands", help="list what can be started")
    listed.set_defaults(run=run_commands)
    start = actions.add_parser("start", help="start one, such as `newsletter make`")
    start.add_argument("command", nargs=argparse.REMAINDER, help="without `saket` and --mode")
    start.set_defaults(run=lambda options: run_start(options, parser))
    status = actions.add_parser("status", help="show the last runs and how they ended")
    status.set_defaults(run=run_status)
    here = actions.add_parser("run", help="for GitHub: run the command that was asked for")
    here.set_defaults(run=run_asked)


def run_where(_options: argparse.Namespace) -> int:
    ready = has_google(local_environment(os.environ))
    if ready:
        show_private("Here. This computer has the credentials, so run the commands directly.")
    else:
        show_private(
            "In the cloud. This computer has no credentials, so put `saket cloud start` before a "
            "command. The owner gets the result by email."
        )
    log(Event.CLOUD, runs_here=ready)
    return 0


def run_commands(_options: argparse.Namespace) -> int:
    for job, areas in ALLOWED.items():
        show_private(f"{job}:")
        for area, names in areas.items():
            show_private(f"  {area}: {', '.join(names.split())}")
    return 0


# From an agent's computer


def repository() -> str:
    """Such as "someone/something", from where this copy was cloned."""
    found = subprocess.run(
        ["git", "remote", "get-url", "origin"],  # noqa: S607
        capture_output=True,
        text=True,
        check=False,
    ).stdout.strip()
    name = re.search(r"([\w.-]+/[\w.-]+?)(?:\.git)?/?$", found.replace(":", "/"))
    if name is None:
        raise OwnerError("This folder isn't a copy of the repo on GitHub")
    return name[1]


def token(environment: Mapping[str, str]) -> str:
    return environment.get("GH_TOKEN", "") or environment.get("GITHUB_TOKEN", "")


def run_start(
    options: argparse.Namespace, parser: Parser, http: Http | None = None, repo: str = ""
) -> int:
    words = [word for word in options.command if word != "--"]
    checked(words, parser)
    job, repo = job_for(words), repo or repository()
    by_hand = (
        f"Open https://github.com/{repo}/actions/workflows/{WORKFLOW}, choose Run workflow on "
        f"main, set job to {job}, and paste this as the command:\n{shlex.join(words)}"
    )
    key = token(os.environ)
    if not key:
        show_private(f"This computer can't start it by itself. {by_hand}")
        return 1
    try:
        (http or Http("GitHub")).send(
            "POST",
            f"{API}/{repo}/actions/workflows/{WORKFLOW}/dispatches",
            repeatable=False,
            headers=bearer(key),
            json={"ref": "main", "inputs": {"job": job, "command": shlex.join(words)}},
        )
    except ServiceError as error:
        if error.status is None:
            raise
        show_private(f"GitHub didn't allow it. {by_hand}")
        return 1
    log(Event.CLOUD, started=PublicId(job))
    if job == "send":
        show_private("The owner has to allow it on GitHub first. The app shows the request.")
    return 0


def run_status(_options: argparse.Namespace, http: Http | None = None, repo: str = "") -> int:
    """Anyone may read this, so it needs no sign-in."""
    key = token(os.environ)
    answer = (http or Http("GitHub")).send(
        "GET",
        f"{API}/{repo or repository()}/actions/workflows/{WORKFLOW}/runs",
        params={"per_page": 5},
        headers=bearer(key) if key else {},
        accept=frozenset({404}),
    )
    if not answer.is_success:
        raise OwnerError(f"GitHub has no {WORKFLOW} on main yet. It comes with the next merge")
    found = answer.json()
    for run in found.get("workflow_runs", []):
        ended = run.get("conclusion") or run["status"]
        show_private(f"{run['created_at']}  {ended}  {run['html_url']}")
    log(Event.CLOUD, runs=len(found.get("workflow_runs", [])))
    return 0


# On GitHub


def on_github() -> bool:
    return os.environ.get("GITHUB_ACTIONS") == "true"


def run_asked(_options: argparse.Namespace) -> int:
    raise OwnerError("Only GitHub runs this. Use `saket cloud start`")


def asked(event: Path, parser: Parser) -> list[str]:
    inputs = json.loads(event.read_text()).get("inputs") or {}
    try:
        words = shlex.split(inputs.get("command", ""))
    except ValueError:
        raise OwnerError("The command has an open quotation mark") from None
    words = words[1:] if words[:1] == ["saket"] else words
    if job_for(words) != inputs.get("job"):
        raise OwnerError(f"That command belongs to the job {job_for(words)}")
    return checked(words, parser)


def needs_the_owners_yes(repo: str, http: Http | None = None) -> None:
    """GitHub makes a missing environment by itself, and that one lets everything through.

    If it can't be seen that `publishing` asks somebody first, nothing is sent.
    """
    key = token(os.environ)
    try:
        found = (http or Http("GitHub")).json(
            "GET", f"{API}/{repo}/environments/{PUBLISHING}", headers=bearer(key) if key else {}
        )
    except ServiceError:
        found = {}
    asks = any(rule.get("reviewers") for rule in found.get("protection_rules") or [])
    if not asks or not found.get("deployment_branch_policy"):
        raise OwnerError(
            f"Nothing was sent. The environment {PUBLISHING} on GitHub must have a required "
            "reviewer and allow only main. docs/SETUP.md has the steps"
        )


def run_on_github(run: Callable[[Sequence[str]], int], parser: Parser) -> int:
    """Runs what was asked for, and tells the owner how it ended."""
    title = "a command"
    with kept_private() as said:
        code = 1
        try:
            words = asked(Path(os.environ["GITHUB_EVENT_PATH"]), parser)
            title = " ".join(words[:2])
            log(Event.CLOUD, command=PublicId("-".join(words[:2])))
            if job_for(words) == "send":
                needs_the_owners_yes(os.environ["GITHUB_REPOSITORY"])
            code = run(words)
        except OwnerError as error:
            log_error(error)
    ended = "done" if code == 0 else "failed"
    body = "\n\n".join([*said, used(METER.lines), _address(os.environ)])
    open_workspace(RunMode.PRODUCTION).alerts.send(f"Saket OS: {title} {ended}", f"{body}\n")
    return code


def used(lines: Sequence[Line]) -> str:
    charged = sum((line.charged_usd for line in lines), Decimal(0))
    requests = sum(line.requests for line in lines)
    return f"Cost: ${charged:.2f} charged, {requests} requests"


def _address(environment: Mapping[str, Any]) -> str:
    names = ("GITHUB_SERVER_URL", "GITHUB_REPOSITORY", "GITHUB_RUN_ID")
    server, repo, run = (environment.get(name, "") for name in names)
    return f"The run: {server}/{repo}/actions/runs/{run}"
