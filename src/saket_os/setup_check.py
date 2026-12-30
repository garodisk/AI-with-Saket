"""`saket setup`: which credentials each workflow needs with the current settings.

It says whether each one is filled in, never its value, and it doesn't sign in anywhere.
"""

import argparse
import os
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from enum import StrEnum

from saket_os.credentials import (
    Setting,
    find_credential,
    local_environment,
    source_for,
    x_token,
)
from saket_os.errors import OwnerError
from saket_os.safe_log import Event, log, log_error
from saket_os.settings import Job, ProviderSettings, load_provider_settings


class Workflow(StrEnum):
    RESEARCH = "research"
    DRAFTS = "drafts"
    INBOX = "inbox"
    VISUALS = "visuals"
    VIDEO = "video"
    PUBLISHING = "publishing"
    ANALYTICS = "analytics"


class Need(StrEnum):
    ALWAYS = "always"
    OPTIONAL = "optional"  # without it the workflow still runs, and says what is missing


class State(StrEnum):
    READY = "ready"
    MISSING = "missing"
    WRONG = "wrong"  # filled in, but with something else


@dataclass(frozen=True)
class Needs:
    jobs: Mapping[Job, Need]
    settings: Mapping[Setting, Need]


GOOGLE = {
    Setting.GOOGLE_CLIENT_ID: Need.ALWAYS,
    Setting.GOOGLE_CLIENT_SECRET: Need.ALWAYS,
    Setting.GOOGLE_REFRESH_TOKEN: Need.ALWAYS,
    Setting.ALERT_EMAIL: Need.ALWAYS,
}

POSTS = GOOGLE | {
    Setting.BUFFER_API_KEY: Need.ALWAYS,
    Setting.YOUTUBE_UPLOAD_TOKEN: Need.OPTIONAL,  # only to go there without Buffer
}

NEEDS = {
    Workflow.RESEARCH: Needs(
        {
            Job.WRITE: Need.ALWAYS,
            Job.SEARCH_WEB: Need.OPTIONAL,
            Job.WATCH_VIDEO: Need.OPTIONAL,
            Job.SEARCH_X: Need.OPTIONAL,
        },
        GOOGLE
        | {
            Setting.X_BEARER_TOKEN: Need.OPTIONAL,
            Setting.YOUTUBE_API_KEY: Need.OPTIONAL,
            Setting.RESEARCH_FOLDER: Need.OPTIONAL,
            Setting.RESEARCH_READER: Need.OPTIONAL,
        },
    ),
    Workflow.DRAFTS: Needs({Job.WRITE: Need.ALWAYS}, GOOGLE),
    Workflow.INBOX: Needs(
        {Job.WRITE: Need.ALWAYS, Job.WATCH_VIDEO: Need.OPTIONAL},
        GOOGLE
        | {
            Setting.DRIVE_INBOX_FOLDER: Need.OPTIONAL,
            Setting.GOOGLE_PHOTOS_TOKEN: Need.OPTIONAL,
        },
    ),
    Workflow.VISUALS: Needs({Job.DESIGN: Need.ALWAYS}, GOOGLE),
    Workflow.VIDEO: Needs(
        {Job.EDIT: Need.ALWAYS}, GOOGLE | {Setting.HEYGEN_API_KEY: Need.OPTIONAL}
    ),
    Workflow.PUBLISHING: Needs({Job.WRITE: Need.OPTIONAL}, POSTS),
    Workflow.ANALYTICS: Needs({Job.WRITE: Need.OPTIONAL}, POSTS),
}


@dataclass(frozen=True)
class Finding:
    setting: Setting
    need: Need
    state: State
    problem: OwnerError | None = None


def findings(
    workflow: Workflow, providers: ProviderSettings, environment: Mapping[str, str]
) -> Iterator[Finding]:
    seen = set()
    for job, need in NEEDS[workflow].jobs.items():
        chosen = providers.for_job(job)
        setting = source_for(chosen).setting
        if setting in seen:
            continue
        seen.add(setting)
        try:
            find_credential(chosen, environment)
            yield Finding(setting, need, State.READY)
        except OwnerError as problem:
            yield Finding(setting, need, State.MISSING, problem)
    for setting, need in NEEDS[workflow].settings.items():
        if not environment.get(setting, "").strip():
            yield Finding(setting, need, State.MISSING)
        elif setting is Setting.X_BEARER_TOKEN and (problem := _wrong_x_token(environment)):
            yield Finding(setting, need, State.WRONG, problem)
        else:
            yield Finding(setting, need, State.READY)


def _wrong_x_token(environment: Mapping[str, str]) -> OwnerError | None:
    try:
        x_token(environment)
    except OwnerError as problem:
        return problem
    return None


def add_command(commands: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    setup = commands.add_parser("setup", help="show the credentials each workflow needs")
    setup.add_argument("workflows", nargs="*", type=Workflow, help="only these, such as: research")
    setup.set_defaults(run=show)


def show(options: argparse.Namespace) -> int:
    environment = local_environment(os.environ)
    providers = load_provider_settings()
    for job, chosen in providers.jobs.items():
        log(Event.JOB, name=job, provider=chosen.provider, auth=chosen.auth)
    ready = True
    for workflow in options.workflows or list(Workflow):
        for found in findings(workflow, providers, environment):
            log(
                Event.CREDENTIAL,
                workflow=workflow,
                setting=found.setting,
                needed=found.need,
                state=found.state,
            )
            if found.problem and (found.need is Need.ALWAYS or found.state is State.WRONG):
                log_error(found.problem)
            ready &= found.state is State.READY or found.need is Need.OPTIONAL
    return 0 if ready else 1
