from datetime import date
from typing import Any

import pytest

from saket_os.errors import OwnerError
from saket_os.safe_log import Event, OwnersName, kept_private, log, log_error
from saket_os.settings import ProviderName


def test_numbers_dates_and_fixed_names_are_logged(capsys: pytest.CaptureFixture[str]) -> None:
    log(Event.JOB, provider=ProviderName.CLAUDE, count=3, ok=True, monday=date(2026, 12, 28))
    assert capsys.readouterr().out == "job provider=claude count=3 ok=True monday=2026-12-28\n"


@pytest.mark.parametrize("value", ["a private headline", b"bytes", ["a list"], None])
def test_free_text_is_refused_without_repeating_it(
    value: Any, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(TypeError) as caught:
        log(Event.JOB, title=value)
    assert "private headline" not in str(caught.value)
    assert capsys.readouterr().out == ""


def test_an_unexpected_error_hides_its_message(capsys: pytest.CaptureFixture[str]) -> None:
    try:
        log(Event.JOB, title="a private headline")  # ty: ignore[invalid-argument-type]
    except TypeError as error:
        log_error(error)
    log_error(ValueError("a private headline"))
    shown = capsys.readouterr().err
    assert "TypeError at safe_log.py:" in shown
    assert "ValueError. The message is hidden" in shown
    assert "private headline" not in shown


def test_an_error_for_the_owner_is_shown(capsys: pytest.CaptureFixture[str]) -> None:
    log_error(OwnerError("SAKET_GROK_API_KEY is missing"))
    assert capsys.readouterr().err == "error: SAKET_GROK_API_KEY is missing\n"


def test_a_name_the_owner_chose_is_only_in_the_email(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    log(Event.VIDEO, project=OwnersName("a-secret-client"), files=2)
    assert "project=a-secret-client files=2" in capsys.readouterr().out  # at the owner's computer
    with kept_private() as said:
        log(Event.VIDEO, project=OwnersName("a-secret-client"), files=2)
    assert said == ["video project=a-secret-client files=2"]
    assert capsys.readouterr().out == "video project=hidden files=2\n"
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    log(Event.VIDEO, project=OwnersName("a-secret-client"), files=2)
    assert "secret" not in capsys.readouterr().out
