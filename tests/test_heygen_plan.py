"""Our side of HeyGen through Codex. A small program stands in for Codex, and nothing is live."""

import sys
from pathlib import Path
from textwrap import dedent
from typing import Any

import pytest

from saket_os.errors import NotSentError, OwnerError, UncertainError
from saket_os.video.avatar import Progress
from saket_os.video.heygen_plan import Codex, HeyGenPlan, Tool
from tests.test_avatar import PLAN

# Answers as Codex's program interface does. `STOP` says after which message it goes silent.
STAND_IN = """
    import json, os, sys
    stop, result = int(sys.argv[1]), json.loads(sys.argv[2])
    for line in sys.stdin:
        message = json.loads(line)
        number = message.get("id")
        if number is None:
            continue
        if number == stop:
            break
        print(json.dumps({"method": "something/else", "params": {}}))
        if number == 1:
            answer = {}
        elif number == 2:
            answer = {"thread": {"id": "t1"}}
        else:
            answer = result or {"structuredContent": {
                "asked": message["params"], "names": sorted(os.environ)}}
        print(json.dumps({"id": number, "result": answer}), flush=True)
"""


def codex(folder: Path, stop: int = 0, result: str = "{}") -> Codex:
    program = folder / "stand_in.py"
    program.write_text(dedent(STAND_IN))
    return Codex(folder, (sys.executable, str(program), str(stop), result))


def test_one_named_request_is_passed_on_without_our_credentials(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SAKET_CLAUDE_SUBSCRIPTION_TOKEN", "made up")
    answer = codex(tmp_path)(Tool.VIDEO, {"videoId": "v"})
    assert answer["asked"] == {
        "threadId": "t1",
        "server": "heygen",
        "tool": "get_video",
        "arguments": {"videoId": "v"},
    }
    assert "CODEX_HOME" in answer["names"]
    assert not any(name.startswith("SAKET") for name in answer["names"])


def test_an_answer_can_be_text(tmp_path: Path) -> None:
    said = '{"content": [{"type": "text", "text": "{\\"status\\": \\"failed\\"}"}]}'
    assert codex(tmp_path, result=said)(Tool.VIDEO, {}) == {"status": "failed"}


@pytest.mark.parametrize("stop", [1, 2])
def test_silence_before_the_request_means_it_never_left(tmp_path: Path, stop: int) -> None:
    with pytest.raises(NotSentError):
        codex(tmp_path, stop)(Tool.ORDER, {})


def test_silence_or_an_error_after_the_request_is_uncertain(tmp_path: Path) -> None:
    with pytest.raises(UncertainError):
        codex(tmp_path, 3)(Tool.ORDER, {})
    with pytest.raises(UncertainError):
        codex(tmp_path, result='{"isError": true, "content": []}')(Tool.ORDER, {})


def test_a_missing_sign_in_or_command_says_so(tmp_path: Path) -> None:
    with pytest.raises(OwnerError, match=r"SETUP\.md"):
        Codex(tmp_path / "absent")(Tool.ACCOUNT, {})
    with pytest.raises(OwnerError, match="isn't installed"):
        Codex(tmp_path, ("no-such-command-here",))(Tool.ACCOUNT, {})


def test_nothing_that_publishes_deletes_or_buys_can_be_named() -> None:
    assert {tool.value for tool in Tool if not tool.value.startswith(("get_", "list_"))} == {
        "create_video_from_avatar"
    }


def test_requests_and_answers_have_heygens_shapes() -> None:
    asked: list[tuple[Tool, Any]] = []
    answers: dict[Tool, dict[str, Any]] = {
        Tool.ACCOUNT: {"credits": {"plan_credits": {"remaining": 519, "limit": 600}}},
        Tool.ORDER: {"videoId": "v1"},
        Tool.VIDEO: {"status": "completed", "video_url": "https://f.test/v"},
        Tool.FILES: {
            "items": [
                {"name": "saket-1-10", "source": {"output_id": "other"}},
                {"name": "saket-1-1", "source": {"output_id": "v1"}},
            ]
        },
        Tool.AVATARS: {"items": [{"id": "a", "name": "A", "avatar_type": "digital_twin"}]},
        Tool.VOICES: {"items": [{"voice_id": "v", "name": "V"}]},
    }

    def ask(tool: Tool, given: Any) -> dict[str, Any]:
        asked.append((tool, given))
        return answers[tool]

    heygen = HeyGenPlan(ask)
    assert heygen.credits_left() == 519
    assert heygen.balance() == "519 credits of the plan"
    assert heygen.order("Hello", PLAN, "saket-1-1") == "v1"
    assert asked[-1][1]["title"] == "saket-1-1"
    assert asked[-1][1]["aspectRatio"] == "9:16"
    assert heygen.find("saket-1-1") == "v1"
    assert heygen.find("saket-2-1") is None
    assert heygen.look("v1").progress is Progress.READY
    answers[Tool.VIDEO] = {"status": "processing"}
    assert heygen.look("v1").progress is Progress.WAITING
    answers[Tool.VIDEO] = {"status": "failed"}
    assert heygen.look("v1").progress is Progress.FAILED
    assert [line.split()[0] for line in heygen.choices()] == ["avatar", "voice"]
    answers[Tool.ORDER] = {}
    with pytest.raises(UncertainError):
        heygen.order("Hello", PLAN, "k")
