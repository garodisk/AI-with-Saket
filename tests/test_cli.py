from pathlib import Path

import pytest

from saket_os import cli, credentials, setup_check, workspace
from saket_os.cli import main
from saket_os.errors import ServiceError
from saket_os.made_up.pages import STORIES
from saket_os.research import commands
from saket_os.research.answers import Report
from saket_os.setup_check import NEEDS, Workflow
from tests.world import World


@pytest.fixture(autouse=True)
def without_the_real_files(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    def without_env_file(process: dict[str, str]) -> dict[str, str]:
        return credentials.local_environment(process, tmp_path / "absent")

    monkeypatch.setattr(setup_check, "local_environment", without_env_file)
    monkeypatch.setattr(workspace, "local_environment", without_env_file)
    monkeypatch.setattr(workspace, "DATA", tmp_path / "data")


def test_edition_shows_a_monday(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["edition"]) == 0
    assert capsys.readouterr().out.startswith("edition monday=20")


def test_setup_lists_what_one_workflow_needs_without_showing_values(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("SAKET_CLAUDE_SUBSCRIPTION_TOKEN", "a-private-token")
    assert main(["setup", "inbox"]) == 1  # Google is always needed, and missing
    shown = capsys.readouterr()
    assert "setting=SAKET_CLAUDE_SUBSCRIPTION_TOKEN needed=always state=ready" in shown.out
    assert "setting=SAKET_GOOGLE_PHOTOS_TOKEN needed=optional state=missing" in shown.out
    assert "HEYGEN" not in shown.out
    assert "a-private-token" not in shown.out + shown.err


@pytest.mark.parametrize(
    ("value", "state", "said"),
    [
        ("AAAA" + "made-up" * 15, "ready", ""),
        ("xai-" + "made-up" * 10, "wrong", "holds a Grok key"),
        ("Bearer AAAA", "wrong", "without the word Bearer"),
        ("made-up", "wrong", "starts with AAAA"),
    ],
)
def test_setup_recognizes_a_wrong_x_token_without_showing_it(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    value: str,
    state: str,
    said: str,
) -> None:
    monkeypatch.setenv("SAKET_X_BEARER_TOKEN", value)
    main(["setup", "research"])
    shown = capsys.readouterr()
    assert f"setting=SAKET_X_BEARER_TOKEN needed=optional state={state}" in shown.out
    assert said in shown.err
    assert "made-up" not in shown.out + shown.err


def test_setup_fails_when_something_needed_is_missing(capsys: pytest.CaptureFixture[str]) -> None:
    assert set(NEEDS) == set(Workflow)
    assert main(["setup"]) == 1
    shown = capsys.readouterr()
    assert "SAKET_CLAUDE_SUBSCRIPTION_TOKEN is missing" in shown.err
    assert "workflow=publishing setting=SAKET_BUFFER_API_KEY needed=always" in shown.out


def test_an_unexpected_error_does_not_show_its_message(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def fail(_mode: object) -> None:
        raise RuntimeError("a private headline")

    monkeypatch.setattr(commands, "open_workspace", fail)
    assert main(["research", "run"]) == 1
    assert "private headline" not in capsys.readouterr().err


def test_an_offline_edition_logs_only_counts(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["research", "run"]) == 0
    assert main(["research", "collect"]) == 0
    shown = capsys.readouterr()
    assert "outcome=delivered" in shown.out
    text = shown.out + shown.err
    for title, body in STORIES:
        assert title not in text
        assert body[:30] not in text
    assert "http" not in text
    [newsletter] = (tmp_path / "data/offline/editions").glob("*/newsletter.md")
    assert newsletter.read_text()


@pytest.mark.parametrize("mode", ["dry-run", "production"])
def test_a_live_run_without_credentials_stops_before_it_starts(
    mode: str, tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(workspace, "public_web", lambda: workspace.MadeUpWeb(workspace.utc_now))
    assert main(["research", "run", "--mode", mode, "--last-try"]) == 1
    assert "is missing" in capsys.readouterr().err
    assert cli.parser().prog == "saket"


def test_only_the_last_try_sends_an_alert_about_a_failure(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    world = World()
    world.model.answers[Report] = ServiceError("Service", "refused the request", 401)
    monkeypatch.setattr(commands, "open_workspace", lambda _mode: world.workspace())
    assert main(["research", "run", "--scheduled"]) == 1
    assert world.mail.sent == []
    assert main(["research", "run", "--scheduled", "--last-try"]) == 1
    assert main(["research", "run", "--last-try"]) == 1
    [(subject, body)] = world.mail.sent
    assert "needs attention" in subject
    assert "HTTP 401" in body
    del world.model.answers[Report]
    assert main(["research", "run"]) == 0
    assert [subject for subject, _ in world.mail.sent][1:] == [
        "This Week in AI — December 28, 2026"
    ]


def test_a_failed_revision_uses_its_own_alert(monkeypatch: pytest.MonkeyPatch) -> None:
    world = World()
    monkeypatch.setattr(commands, "open_workspace", lambda _mode: world.workspace())
    main(["research", "run"])
    world.model.answers[Report] = ServiceError("Service", "refused the request", 401)
    assert main(["research", "run", "--new-revision", "--last-try"]) == 1
    assert "2026-12-28-r2 needs attention" in world.mail.sent[-1][0]
    assert 'failure_alert": null' in world.store.text("editions/2026-12-28/manifest.json")


def test_spending_shows_each_limit(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["spending"]) == 0
    assert "spending service=openrouter month_usd=0.00 limit_usd=5 nearly_used=False" in (
        capsys.readouterr().out
    )
