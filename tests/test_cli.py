from pathlib import Path

import pytest

from saket_os import cli, credentials
from saket_os.cli import main


@pytest.fixture(autouse=True)
def without_the_real_env_file(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    absent = tmp_path / "absent"
    monkeypatch.setattr(
        cli, "local_environment", lambda process: credentials.local_environment(process, absent)
    )


def test_edition_shows_a_monday(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["edition"]) == 0
    assert capsys.readouterr().out.startswith("edition monday=20")


def test_only_the_chosen_job_needs_its_credential(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("SAKET_CLAUDE_SUBSCRIPTION_TOKEN", "a-private-token")
    assert main(["jobs", "write"]) == 0
    shown = capsys.readouterr()
    assert "setting=SAKET_CLAUDE_SUBSCRIPTION_TOKEN credential=ready" in shown.out
    assert shown.err == ""
    assert "a-private-token" not in shown.out


def test_every_missing_credential_is_listed(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["jobs"]) == 1
    shown = capsys.readouterr()
    assert shown.out.count("credential=missing") == 3
    assert "SAKET_GROK_API_KEY is missing" in shown.err


def test_an_unexpected_error_does_not_show_its_message(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def fail() -> None:
        raise RuntimeError("a private headline")

    monkeypatch.setattr(cli, "load_provider_settings", fail)
    assert main(["jobs"]) == 1
    assert "private headline" not in capsys.readouterr().err
