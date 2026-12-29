"""What the owner said about each version, and what later drafts learn from it."""

import json

import pytest

from saket_os.cli import main
from saket_os.drafts import commands as drafts
from saket_os.drafts.book import load_book, read_text
from saket_os.feedback import Verdict, commands, load_feedback
from saket_os.feedback.examples import liked_texts
from saket_os.newsletter import commands as newsletter
from saket_os.preferences import load_preferences
from saket_os.research.ledger import correct
from saket_os.visuals import commands as visuals
from tests.test_drafts import MONDAY, world
from tests.world import World

__all__ = ["world"]  # the fixture


@pytest.fixture
def desk(world: World, monkeypatch: pytest.MonkeyPatch) -> World:
    for module in (commands, drafts, newsletter, visuals):
        monkeypatch.setattr(module, "open_workspace", lambda _mode: world.workspace())
    assert main(["drafts", "create"]) == 0
    return world


def test_a_change_is_kept_with_the_version_they_were_looking_at(desk: World) -> None:
    assert main(["drafts", "revise", "linkedin-1", "Shorter"]) == 0
    assert main(["drafts", "revise", "linkedin-1", "Warmer"]) == 0
    assert main(["visuals", "make", "carousel", "--about", "agents"]) == 0
    assert main(["visuals", "revise", "carousel-1", "Fewer words", "--page", "2"]) == 0
    said = load_feedback(desk.store).said
    assert [(s.piece, s.version, s.words) for s in said] == [
        ("linkedin-1", 1, "Shorter"),
        ("linkedin-1", 2, "Warmer"),
        ("carousel-1", 1, "page 2: Fewer words"),
    ]
    assert {s.verdict for s in said} == {Verdict.CHANGE}
    assert not load_preferences(desk.store).kept  # one piece is no lasting rule
    assert not liked_texts(desk.store)


def test_a_change_that_failed_is_not_kept(desk: World) -> None:
    assert main(["drafts", "revise", "nothing-7", "Shorter"]) == 1
    assert not load_feedback(desk.store).said


def test_liked_drafts_become_examples_until_the_owner_thinks_again(desk: World) -> None:
    book = load_book(desk.store, MONDAY)
    liked = read_text(desk.store, book, book.find("linkedin-1"))
    assert main(["feedback", "add", "linkedin-1", "short and concrete", "--liked"]) == 0
    assert liked_texts(desk.store) == [liked]
    assert main(["drafts", "revise", "linkedin-2", "Shorter"]) == 0
    given = json.loads(desk.model.asked[-1].evidence)
    assert given["earlier_drafts_the_owner_liked"] == [liked]
    assert main(["feedback", "add", "linkedin-1", "on second thought", "--disliked"]) == 0
    assert liked_texts(desk.store) == []


def test_a_liked_draft_with_a_corrected_fact_is_no_example(desk: World) -> None:
    assert main(["feedback", "add", "linkedin-1", "--liked"]) == 0
    draft = load_book(desk.store, MONDAY).find("linkedin-1")
    correct(desk.workspace(), MONDAY, next(iter(draft.latest.claims)), "")
    assert liked_texts(desk.store) == []


def test_only_the_newest_three_are_shown(desk: World) -> None:
    names = [d.id for d in load_book(desk.store, MONDAY).drafts][:4]
    for name in names:
        assert main(["feedback", "add", name, "--liked"]) == 0
    book = load_book(desk.store, MONDAY)
    newest = [read_text(desk.store, book, book.find(name))[:3000] for name in names[:0:-1]]
    assert liked_texts(desk.store) == newest


def test_what_was_said_is_shown_here_and_never_in_a_log(
    desk: World, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    assert main(["feedback", "add", "x-1", "too stiff", "--disliked", "--version", "1"]) == 0
    assert "too stiff" not in capsys.readouterr().out
    assert main(["feedback", "list", "x-1"]) == 0
    assert "x-1 v1  disliked: too stiff" in capsys.readouterr().out
    assert main(["feedback", "add", "x-1", "--liked", "--version", "9"]) == 1
    assert main(["feedback", "add", "absent", "--liked"]) == 1
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    assert main(["feedback", "list"]) == 1
    said = capsys.readouterr()
    assert "too stiff" not in said.out + said.err
