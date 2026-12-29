"""What the owner asked us to remember, and the commands that plain requests need."""

import re
from collections.abc import Iterator
from pathlib import Path

import pytest

from saket_os.cli import main, parser
from saket_os.drafts import commands as drafts
from saket_os.drafts.commands import writer_for
from saket_os.errors import OwnerError, ServiceError
from saket_os.inbox import commands as inbox
from saket_os.inbox.work import load_log
from saket_os.preferences import add, change, load_preferences, preferences_text
from saket_os.preferences import commands as preferences
from saket_os.research import commands as research
from saket_os.research.answers import Ideas
from saket_os.research.edition import run_edition
from saket_os.research.settings import load_research_settings, load_sources
from tests.world import World

SKILL = Path(".agents/skills/saket/SKILL.md")


@pytest.fixture
def world(monkeypatch: pytest.MonkeyPatch) -> Iterator[World]:
    world = World()
    for module in (preferences, drafts, inbox, research):
        monkeypatch.setattr(module, "open_workspace", lambda _mode: world.workspace())
    yield world


def test_a_preference_is_kept_once_changed_and_forgotten(
    world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["preferences", "add", "Shorter  LinkedIn posts"]) == 0
    assert main(["preferences", "add", "shorter linkedin posts"]) == 0
    assert "Shorter" not in capsys.readouterr().out  # a log can be public
    assert main(["preferences", "list"]) == 0
    assert "p-1  2026-12-28  Shorter LinkedIn posts" in capsys.readouterr().out
    assert main(["preferences", "change", "p-1", "End with a question"]) == 0
    assert [p.text for p in load_preferences(world.store).kept] == ["End with a question"]
    assert main(["preferences", "remove", "p-1"]) == 0
    assert preferences_text(world.store) == ""
    assert add(world.store, "New", world.now().date()).id == "p-2"  # a name is never used again
    assert main(["preferences", "remove", "p-1"]) == 1


def test_a_preference_is_a_sentence_and_not_a_document(world: World) -> None:
    for text in ("  ", "x" * 501):
        with pytest.raises(OwnerError, match="characters"):
            add(world.store, text, world.now().date())
    add(world.store, "One", world.now().date())
    with pytest.raises(OwnerError, match="characters"):
        change(world.store, "p-1", "x" * 501)


def test_drafts_and_the_edition_are_written_with_what_is_remembered(world: World) -> None:
    add(world.store, "Use cricket examples", world.now().date())
    _, manifest = run_edition(world.workspace(), load_research_settings(), load_sources())
    ideas, *_ = [r for r in world.model.asked if r.output is Ideas]
    assert "cricket" in ideas.instructions
    assert "cricket" not in (ideas.evidence or "")
    world.model.asked.clear()
    drafts.create(world.workspace(), manifest.edition)
    assert world.model.asked
    assert all("cricket" in request.instructions for request in world.model.asked)


def test_a_thought_typed_now_becomes_drafts_without_an_email(
    world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    thought = "I think most people pay for the wrong plan."
    assert main(["inbox", "draft", thought]) == 0
    assert "state=drafted" in capsys.readouterr().out
    assert world.mail.sent == []
    [handled] = load_log(world.store).items.values()
    assert writer_for(world.workspace(), handled.id).book.drafts
    world.model.asked.clear()
    assert main(["inbox", "draft", thought]) == 0  # the same again asks nothing
    assert world.model.asked == []


def test_a_typed_thought_leaves_other_items_emails_alone(world: World) -> None:
    world.mail.error = ServiceError("Gmail", "refused the request", 403)
    assert main(["inbox", "run"]) == 1
    world.mail.error = None
    assert main(["inbox", "draft", "I think most people pay for the wrong plan."]) == 0
    assert world.mail.sent == []
    main(["inbox", "run"])
    [(subject, _)] = world.mail.sent
    assert subject.startswith("Your inbox: ")
    assert main(["inbox", "draft", " "]) == 1


def test_a_quick_look_does_not_make_an_edition_miss_the_days_before(world: World) -> None:
    assert main(["research", "latest", "--hours", "1"]) == 0
    _, manifest = run_edition(world.workspace(), load_research_settings(), load_sources())
    fresh = World()
    _, usual = run_edition(fresh.workspace(), load_research_settings(), load_sources())
    assert manifest.headlines == usual.headlines


def test_the_latest_headlines_need_no_model(
    world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["research", "latest", "--hours", "72", "--most", "3"]) == 0
    shown = capsys.readouterr().out
    assert shown.count("https://") == 3
    assert world.model.asked == []
    assert main(["research", "latest", "--hours", "0"]) == 1


# The skill


def commands_in(text: str) -> list[str]:
    """Each `area action` that the skill names, such as `drafts revise`."""
    areas = "research|inbox|drafts|preferences|video|publish|analytics"
    return re.findall(rf"`(?:uv run saket )?((?:{areas}) [a-z-]+)", text)


def test_every_command_the_skill_names_exists(capsys: pytest.CaptureFixture[str]) -> None:
    named = commands_in(SKILL.read_text())
    assert len(set(named)) > 15
    for command in set(named):
        with pytest.raises(SystemExit) as stopped:
            parser().parse_args([*command.split(), "--help"])
        assert stopped.value.code == 0, command
    capsys.readouterr()


def test_operating_is_the_default_and_changes_no_code() -> None:
    rules, skill = Path("AGENTS.md").read_text(), SKILL.read_text()
    assert rules.index("## Two modes") < rules.index("## Start here for development")
    assert "**Operating is the default.**" in rules
    assert "**Developing starts only when the owner asks for it**" in rules
    for text in (rules, skill):
        assert "Shall I make this a development task?" in text
    assert "Change no code" in skill


def test_claude_code_and_codex_read_the_same_skill() -> None:
    assert Path(".claude/skills/saket").resolve() == SKILL.parent.resolve()
    start = SKILL.read_text().split("---")[1]
    assert re.search(r"^name: saket$", start, re.MULTILINE)
