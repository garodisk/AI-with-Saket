"""One command on GitHub: only allowed ones, no private word in the log, the answer by email."""

import argparse
import json
import re
import shlex
from pathlib import Path
from typing import Any

import httpx
import pytest

from saket_os import cloud
from saket_os.cli import main, parser
from saket_os.cloud import ALLOWED, COSTS_MONEY, checked, job_for, run_start, run_status
from saket_os.credentials import Setting
from saket_os.drafts import commands as drafts
from saket_os.errors import OwnerError
from saket_os.publishing import commands as sending
from saket_os.settings import Auth, Job, ProviderName, load_provider_settings
from tests.test_drafts import world
from tests.test_providers import Service
from tests.world import World

__all__ = ["world"]  # the fixture

TEXT = Path(".github/workflows/operate.yml").read_text()
JOBS = dict(re.findall(r"^  (\w+):\n    if: (.+(?:\n(?!  \w).*)*)", TEXT, re.MULTILINE))


def commands_of(root: argparse.ArgumentParser) -> dict[str, argparse.ArgumentParser]:
    [found] = [a for a in root._actions if isinstance(a, argparse._SubParsersAction)]
    return dict(found.choices)


def test_every_allowed_command_exists_and_belongs_to_one_job() -> None:
    root = commands_of(parser())
    seen = set()
    for job, areas in ALLOWED.items():
        for area, names in areas.items():
            for name in names.split():
                assert name in commands_of(root[area]), (area, name)
                assert (area, name) not in seen
                seen.add((area, name))
                assert job_for([area, name]) == job


def test_only_one_job_can_send_and_no_command_there_can_do_more() -> None:
    assert ALLOWED["send"] == {"publish": "send"}
    others = [areas.get("publish", "") for job, areas in ALLOWED.items() if job != "send"]
    assert not {"send", "approve", "retry", "done"} & set(" ".join(others).split())


def test_every_option_that_spends_is_known() -> None:
    """A new one must be added to the list, or the cloud could use it."""
    root = commands_of(parser())
    for areas in ALLOWED.values():
        for area, names in areas.items():
            for name in names.split():
                options = {action.dest for action in commands_of(root[area])[name]._actions}
                spends = {o for o in options if re.search("paid|usd|credits|buy", o)}
                assert spends <= set(COSTS_MONEY)


@pytest.mark.parametrize(
    ("command", "reason"),
    [
        ("research run", "doesn't run that"),
        ("video avatar talk", "doesn't run that"),
        ("publish approve x --code 12345678", "doesn't run that"),
        ("google sign-in", "doesn't run that"),
        ("newsletter", "doesn't run that"),
        ("newsletter make --mode offline", "Leave out --mode"),
        ("newsletter make --mod offline", "Leave out --mode"),
        ("research refresh x --paid", "costs money"),
        ("research refresh x --pai", "costs money"),
        ("newsletter take --file /proc/self/environ", "name in the inbox"),
        ("video add talk pyproject.toml", "name in the inbox"),
        ("video new ../secret.mov", "name in the inbox"),
        ("newsletter revise my private words here", "has a mistake"),
        ("publish send", "one post and its code"),
        ("publish send x-1", "one post and its code"),
    ],
)
def test_what_the_cloud_refuses(
    command: str, reason: str, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(OwnerError, match=reason) as error:
        checked(shlex.split(command), parser)
    said = capsys.readouterr()
    assert "private" not in said.out + said.err + str(error.value)


@pytest.fixture
def github(world: World, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Any:
    """Starts a command there, as the workflow does."""
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv("GITHUB_EVENT_PATH", str(tmp_path / "event.json"))
    monkeypatch.setenv("GITHUB_SERVER_URL", "https://github.com")
    monkeypatch.setenv("GITHUB_REPOSITORY", "someone/something")
    monkeypatch.setenv("GITHUB_RUN_ID", "7")
    for module in (cloud, drafts):
        monkeypatch.setattr(module, "open_workspace", lambda _mode: world.workspace())

    def start(job: str, command: str) -> int:
        event = {"inputs": {"job": job, "command": command}}
        (tmp_path / "event.json").write_text(json.dumps(event))
        return main(["cloud", "run"])

    return start


def test_the_answer_goes_to_the_owner_and_not_into_the_log(
    world: World, github: Any, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["drafts", "create"]) == 0
    capsys.readouterr()
    world.mail.sent.clear()
    assert github("content", "saket drafts show linkedin-1") == 0
    said = capsys.readouterr()
    [(subject, body)] = world.mail.sent
    assert subject == "Saket OS: drafts show done"
    book = json.loads(world.store.text("drafts/2026-12-28/drafts.json"))
    [file] = [d["versions"][-1]["file"] for d in book["drafts"] if d["id"] == "linkedin-1"]
    words = world.store.text(f"drafts/2026-12-28/{file}").strip().splitlines()[-1]
    assert words in body and words not in said.out + said.err
    assert "Cost: $0.00 charged" in body and "cloud command=drafts-show" in body
    assert body.endswith("The run: https://github.com/someone/something/actions/runs/7\n")


def test_a_failure_is_told_and_the_owners_words_stay_out_of_the_log(
    world: World, github: Any, capsys: pytest.CaptureFixture[str]
) -> None:
    world.mail.sent.clear()
    assert github("content", 'drafts revise nothing-9 "my private words"') == 1
    assert github("content", "drafts revise nothing-9 my private words") == 1
    assert github("content", 'drafts show "open') == 1
    assert github("content", "publish send") == 1  # not in this job
    said = capsys.readouterr()
    assert "private" not in said.out + said.err
    assert [subject for subject, _ in world.mail.sent] == [
        "Saket OS: drafts revise failed",
        "Saket OS: a command failed",
        "Saket OS: a command failed",
        "Saket OS: a command failed",
    ]
    assert "belongs to the job send" in world.mail.sent[-1][1]


def test_a_reason_that_quotes_something_goes_by_email_only(
    world: World, github: Any, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def fails(_options: argparse.Namespace) -> int:
        raise OwnerError('The bar "Secret plan" must show its own value')

    monkeypatch.setattr(drafts, "run_list", fails)
    world.mail.sent.clear()
    assert github("content", "drafts list") == 1
    said = capsys.readouterr()
    assert "Secret plan" not in said.out + said.err
    assert "the reason is in the email" in said.err
    assert 'The bar "Secret plan"' in world.mail.sent[-1][1]


GUARDED = {
    "protection_rules": [{"type": "required_reviewers", "reviewers": [{"type": "User"}]}],
    "deployment_branch_policy": {"protected_branches": False, "custom_branch_policies": True},
}


@pytest.mark.parametrize(
    "answer",
    [
        httpx.Response(404),
        httpx.Response(403),
        httpx.Response(200, json={"protection_rules": [], "deployment_branch_policy": None}),
        httpx.Response(200, json=GUARDED | {"protection_rules": [{"type": "wait_timer"}]}),
        httpx.Response(200, json=GUARDED | {"protection_rules": [{"reviewers": []}]}),
        httpx.Response(200, json=GUARDED | {"deployment_branch_policy": None}),
    ],
)
def test_nothing_is_sent_unless_github_asks_the_owner_first(
    answer: httpx.Response, world: World, github: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    ran: list[str] = []
    monkeypatch.setattr(sending, "run_send", lambda options: ran.append(options.post) or 0)
    monkeypatch.setattr(cloud, "Http", lambda _name: Service(answer).http)
    world.mail.sent.clear()
    assert github("send", "publish send x-1 --code 12345678") == 1
    assert ran == [] and "must have a required reviewer" in world.mail.sent[-1][1]


def test_an_approved_post_is_sent_when_github_asks_the_owner(
    github: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    ran: list[str] = []
    service = Service(httpx.Response(200, json=GUARDED))
    monkeypatch.setattr(sending, "run_send", lambda options: ran.append(options.post) or 0)
    monkeypatch.setattr(cloud, "Http", lambda _name: service.http)
    assert github("send", "publish send x-1 --code 12345678") == 0
    assert ran == ["x-1"]
    assert str(service.requests[0].url).endswith("/someone/something/environments/publishing")


def test_nobody_runs_it_elsewhere(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["cloud", "run"]) == 1
    assert "Only GitHub runs this" in capsys.readouterr().err


def start(command: str, service: Service) -> int:
    options = argparse.Namespace(command=shlex.split(command))
    return run_start(options, parser, service.http, "someone/something")


def test_an_agent_starts_it_with_the_key_it_has(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("GH_TOKEN", "lent")
    service = Service(httpx.Response(204), httpx.Response(403))
    assert start('newsletter revise story-3 "Shorter, please"', service) == 0
    assert service.sent() == {
        "ref": "main",
        "inputs": {"job": "content", "command": "newsletter revise story-3 'Shorter, please'"},
    }
    assert service.requests[0].headers["Authorization"] == "Bearer lent"
    assert "/someone/something/actions/workflows/operate.yml/" in str(service.requests[0].url)
    assert start("publish send x-1 --code 12345678", service) == 1
    said = capsys.readouterr().out
    assert "set job to send" in said and "publish send x-1 --code 12345678" in said


def test_without_a_key_the_owner_gets_what_to_paste(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    for name in ("GH_TOKEN", "GITHUB_TOKEN"):
        monkeypatch.delenv(name, raising=False)
    assert start("visuals ideas", Service()) == 1
    assert "actions/workflows/operate.yml" in capsys.readouterr().out
    with pytest.raises(OwnerError):
        start("research run", Service())


def test_anyone_can_see_how_it_ended(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv("GH_TOKEN", raising=False)
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    runs = [
        {"created_at": "T1", "status": "waiting", "conclusion": None, "html_url": "https://a"},
        {
            "created_at": "T0",
            "status": "completed",
            "conclusion": "success",
            "html_url": "https://b",
        },
    ]
    service = Service(httpx.Response(200, json={"workflow_runs": runs}))
    assert run_status(argparse.Namespace(), service.http, "someone/something") == 0
    said = capsys.readouterr().out
    assert "T1  waiting" in said and "T0  success" in said
    assert "Authorization" not in service.requests[0].headers
    with pytest.raises(OwnerError, match="next merge"):
        run_status(argparse.Namespace(), Service(httpx.Response(404)).http, "someone/something")


# The workflow


def test_the_workflow_never_prints_the_command() -> None:
    steps = TEXT.split("\njobs:\n")[1]
    assert "inputs.command" not in TEXT and "github.event" not in TEXT
    assert "run-name" not in TEXT
    assert set(JOBS) == set(ALLOWED)
    assert steps.count("saket cloud run") == len(ALLOWED)


def test_each_job_has_only_its_own_credentials() -> None:
    has = {job: set(re.findall(r"secrets\.(\w+)", text)) for job, text in JOBS.items()}
    assert "environment: publishing" in JOBS["send"]
    assert Setting.YOUTUBE_UPLOAD_TOKEN in has["send"]
    assert Setting.BUFFER_API_KEY not in has["media"]
    assert not any("CLAUDE" in name or "GEMINI" in name for name in has["send"])
    for job, names in has.items():
        assert Setting.HEYGEN_API_KEY not in names
        assert Setting.X_BEARER_TOKEN not in names  # it is paid
        if job != "send":
            assert Setting.YOUTUBE_UPLOAD_TOKEN not in names


def test_on_github_another_provider_designs_and_edits_and_none_is_paid(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    here = load_provider_settings()
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    there = load_provider_settings()
    for job in (Job.DESIGN, Job.EDIT):
        assert here.for_job(job).provider is ProviderName.CODEX
        assert there.for_job(job).provider is ProviderName.CLAUDE
        assert there.for_job(job).auth is Auth.SUBSCRIPTION
    assert there.for_job(Job.WRITE) == here.for_job(Job.WRITE)
