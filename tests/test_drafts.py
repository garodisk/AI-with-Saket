import json
from pathlib import Path
from typing import Any

import pytest

from saket_os.cli import main
from saket_os.drafts import commands
from saket_os.drafts.book import Kind, State, load_book, state_of
from saket_os.drafts.commands import create
from saket_os.drafts.from_edition import chosen_idea, edition_ideas, usable_ideas, writer_for
from saket_os.drafts.settings import load_draft_settings
from saket_os.drafts.writing import SAMPLES, Piece, Pieces, Script, x_length
from saket_os.errors import OwnerError
from saket_os.evidence import Passage
from saket_os.providers import Request
from saket_os.publishing.posts import State as PostState
from saket_os.publishing.posts import load_queue, save_queue
from saket_os.publishing.prepare import Wanted, prepare
from saket_os.publishing.settings import load_publishing_settings
from saket_os.research.answers import Audience, Language
from saket_os.research.edition import run_edition
from saket_os.research.ledger import batch_material, chosen_batch, correct, said_elsewhere
from saket_os.research.settings import load_research_settings
from saket_os.safe_log import PublicId, show_private
from saket_os.visuals import commands as visuals
from tests.test_research import SOURCES
from tests.world import World, made_up

MONDAY = "2026-12-28"


@pytest.fixture
def world() -> World:
    world = World()
    run_edition(world.workspace(), load_research_settings(), SOURCES)
    return world


def states(world: World) -> dict[str, State]:
    book = load_book(world.store, MONDAY)
    claims = dict(batch_material(world.store, MONDAY).claims)
    return {draft.id: state_of(world.store, book, draft, claims) for draft in book.drafts}


def test_an_edition_gives_a_week_of_drafts(world: World) -> None:
    create(world.workspace(), MONDAY)
    book = load_book(world.store, MONDAY)
    kinds = [draft.kind for draft in book.drafts]
    assert (kinds.count(Kind.LINKEDIN_POST), kinds.count(Kind.X_POST)) == (4, 6)
    assert {Kind.SUBSTACK, Kind.LINKEDIN_NEWSLETTER} <= set(kinds)
    assert len({draft.audience for draft in book.drafts}) > 1
    post = world.store.text(f"drafts/{MONDAY}/x-1-v1.txt")
    assert "http" not in post
    assert x_length(post.strip()) <= load_draft_settings().x_posts.max_characters
    assert "](https://" in world.store.text(f"drafts/{MONDAY}/newsletter/v1/substack.md")
    assert "Sources:\nhttps://" in world.store.text(f"drafts/{MONDAY}/linkedin-1-v1.txt")
    assert "linkedin-4" in world.store.text(f"drafts/{MONDAY}/overview.md")


def test_running_again_asks_for_nothing_and_keeps_edits(world: World) -> None:
    create(world.workspace(), MONDAY)
    world.store.files[f"drafts/{MONDAY}/x-1-v1.txt"] = b"my words"
    asked = len(world.model.asked)
    create(world.workspace(), MONDAY)
    assert len(world.model.asked) == asked
    assert world.store.text(f"drafts/{MONDAY}/x-1-v1.txt") == "my words"
    assert states(world)["x-1"] is State.EDITED


def test_only_missing_posts_are_written(world: World) -> None:
    def two(request: Request[Pieces]) -> Pieces:
        return Pieces(pieces=made_up(Pieces, request).pieces[:2])

    world.model.answers[Pieces] = two
    create(world.workspace(), MONDAY)
    assert len(states(world)) == 2 + 2 + 2
    del world.model.answers[Pieces]
    create(world.workspace(), MONDAY)
    assert len(states(world)) == 12


def test_correcting_a_claim_marks_only_the_drafts_that_used_it(world: World) -> None:
    create(world.workspace(), MONDAY)
    book = load_book(world.store, MONDAY)
    [claim] = book.find("linkedin-2").latest.claims
    using = {draft.id for draft in book.drafts if claim in draft.latest.claims}
    assert using != set(states(world))
    correct(world.workspace(), MONDAY, claim, "PaperKite needs 32 gigabytes of memory")
    assert {name for name, state in states(world).items() if state is State.OUTDATED} == using


def test_a_revision_follows_the_corrected_claim_and_keeps_the_old_version(world: World) -> None:
    create(world.workspace(), MONDAY)
    [claim] = load_book(world.store, MONDAY).find("x-1").latest.claims
    correct(world.workspace(), MONDAY, claim, "It costs 32 dollars")

    def follow(request: Request[Piece]) -> Piece:
        text = next(c for c in json.loads(request.evidence)["claims"] if c["id"] == claim)["text"]
        return Piece(
            title="T",
            audience=Audience.GENERAL,
            passages=[Passage(text=text, claim_ids=[claim])],
        )

    world.model.answers[Piece] = follow
    writer_for(world.workspace(), MONDAY).revise("x-1", "Use the corrected price")
    assert world.store.text(f"drafts/{MONDAY}/x-1-v2.txt") == "It costs 32 dollars\n"
    assert f"drafts/{MONDAY}/x-1-v1.txt" in world.store.files
    assert states(world)["x-1"] is State.READY


def test_a_withdrawn_claim_cannot_be_cited(world: World) -> None:
    create(world.workspace(), MONDAY)
    [claim] = load_book(world.store, MONDAY).find("x-1").latest.claims
    correct(world.workspace(), MONDAY, claim, "")
    assert claim not in batch_material(world.store, MONDAY).claims
    assert states(world)["x-1"] is State.OUTDATED
    with pytest.raises(OwnerError, match="no claim"):
        correct(world.workspace(), MONDAY, "c-0000000000", "")


def with_a_bookmark(world: World) -> tuple[str, str]:
    """The edition as an earlier version made it: idea 1 rests on a private bookmark."""
    ideas = edition_ideas(world.workspace(), MONDAY)
    path = f"editions/{MONDAY}/sources.jsonl"
    lines = [json.loads(line) for line in world.store.text(path).splitlines()]
    private = ideas.ideas[0].claim_ids[0]
    for line in lines:
        if private in {claim["id"] for claim in line["claims"]}:
            line["access"] = "private_export"
    world.store.files[path] = "".join(f"{json.dumps(line)}\n" for line in lines).encode()
    ideas.ideas[0].angle = SAVED
    world.store.files[f"editions/{MONDAY}/ideas.json"] = ideas.model_dump_json().encode()
    return private, SAVED


SAVED = "A made-up thing that was saved privately"


def test_an_idea_from_a_bookmark_never_reaches_a_draft_a_script_or_a_visual(
    world: World, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    with_a_bookmark(world)
    for area in (commands, visuals):
        monkeypatch.setattr(area, "open_workspace", lambda _mode: world.workspace())
    world.model.asked.clear()
    create(world.workspace(), MONDAY)
    assert main(["drafts", "script", "1"]) == 1
    assert main(["visuals", "make", "carousel", "--idea", "1"]) == 1
    assert capsys.readouterr().err.count("private or was withdrawn") == 2
    assert world.model.asked
    assert SAVED not in str(world.model.asked)
    # The others keep their numbers, which are their places in the file.
    ideas = edition_ideas(world.workspace(), MONDAY).ideas
    other = usable_ideas(world.workspace(), MONDAY)[-1]
    assert main(["drafts", "script", str(ideas.index(other) + 1)]) == 0
    assert f'"{other.title}"' in str(world.model.asked[-1].evidence)


def test_nothing_is_made_from_the_ideas_of_an_old_edition_with_bookmarks(world: World) -> None:
    """They were written by a step that saw the bookmarks, also those that cite only open claims."""
    path = f"editions/{MONDAY}/manifest.json"
    old = json.loads(world.store.text(path))
    assert old.pop("kept_apart") is True
    world.store.files[path] = json.dumps(old).encode()
    assert usable_ideas(world.workspace(), MONDAY)  # it used no report about X
    world.store.files[path] = json.dumps(old | {"x_files": ["x-research.md"]}).encode()
    assert usable_ideas(world.workspace(), MONDAY) == []
    ledger = f"editions/{MONDAY}/sources.jsonl"
    lines = [json.loads(line) for line in world.store.text(ledger).splitlines()]
    for claim in (claim for line in lines for claim in line["claims"]):
        claim["event"] = SAVED
    world.store.files[ledger] = "".join(f"{json.dumps(line)}\n" for line in lines).encode()
    material = batch_material(world.store, MONDAY)
    titles = {source.title for source in material.sources.values()}
    assert {claim.event for claim in material.claims.values()} <= titles
    with pytest.raises(OwnerError, match="Choose another one"):
        chosen_idea(world.workspace(), MONDAY, 2)


@pytest.mark.parametrize("text", ["", "It says something else now"])
def test_an_idea_whose_fact_was_corrected_later_is_not_used(world: World, text: str) -> None:
    idea = edition_ideas(world.workspace(), MONDAY).ideas[0]
    world.pass_time(hours=1)
    correct(world.workspace(), MONDAY, idea.claim_ids[0], text)
    world.model.asked.clear()
    create(world.workspace(), MONDAY)
    written = [r for r in world.model.asked if r.output is Pieces]
    assert written
    seen = " ".join(str(r.evidence) for r in written)
    assert f'"{idea.title}"' not in seen
    assert '"Made-up idea 2"' in seen


def test_correcting_a_fact_at_the_keyboard_takes_the_approval_back(
    world: World,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    world.local = tmp_path
    monkeypatch.setattr(commands, "open_workspace", lambda _mode: world.workspace())
    create(world.workspace(), MONDAY)
    queue, channel = load_queue(world.store), load_publishing_settings().channels["x"]
    book = load_book(world.store, MONDAY)
    [claim] = book.find("x-1").latest.claims
    other = next(
        d.id for d in book.drafts if d.kind is Kind.X_POST and claim not in d.latest.claims
    )
    for name in ("x-1", other):
        post = prepare(world.workspace(), queue, Wanted(name, "x", MONDAY), channel)
        post.approved_code = post.code
    queue.find(f"x-{MONDAY}-x-1").state = PostState.PREPARED
    save_queue(world.store, queue)
    assert main(["drafts", "correct", claim, "--withdraw"]) == 0
    assert "1 approved post" in capsys.readouterr().out
    assert [bool(p.approved_code) for p in load_queue(world.store).posts] == [False, True]
    # A post that Buffer already has can't be taken back from here, so the owner must hear of it.
    queue = load_queue(world.store)
    queue.posts[1].state = PostState.HANDED_OVER
    save_queue(world.store, queue)
    [claim] = book.find(other).latest.claims
    assert main(["drafts", "correct", claim, "--withdraw"]) == 0
    assert f"{queue.posts[1].id} is already at" in capsys.readouterr().out


def says(text: str, claim: str) -> Any:
    passages = [Passage(text=text, claim_ids=[]), Passage(text="It exists", claim_ids=[claim])]
    return lambda _request: Piece(title="T", audience=Audience.GENERAL, passages=passages)


INVENTED = [
    "I tried it last week and loved it",
    "We\u2019ve recently tested this",
    "When I used it, it was fast",
    "My client saves hours",
    "Maine khud try kiya",
]


@pytest.mark.parametrize("text", INVENTED)
def test_an_invented_experience_never_reaches_a_draft(world: World, text: str) -> None:
    create(world.workspace(), MONDAY)
    [claim] = load_book(world.store, MONDAY).find("x-1").latest.claims
    world.model.answers[Piece] = says(text, claim)
    writer_for(world.workspace(), MONDAY).revise("x-1", "Make it personal")
    assert world.store.text(f"drafts/{MONDAY}/x-1-v2.txt") == "It exists\n"
    assert "never reported" in world.model.asked[-1].instructions


def test_an_experience_the_owner_reports_is_allowed(world: World) -> None:
    create(world.workspace(), MONDAY)
    [claim] = load_book(world.store, MONDAY).find("x-1").latest.claims
    world.model.answers[Piece] = says("I tried it on Monday", claim)
    writer_for(world.workspace(), MONDAY).revise("x-1", "Say that I tried it on Monday")
    assert "I tried it" in world.store.text(f"drafts/{MONDAY}/x-1-v2.txt")


def test_a_post_that_is_still_too_long_is_not_offered(world: World) -> None:
    def long(request: Request[Pieces]) -> Pieces:
        answer = made_up(Pieces, request)
        first = answer.pieces[0]
        text = f"{first.passages[0].text} {'word ' * 300}"
        passage = first.passages[0].model_copy(update={"text": text})
        longer = first.model_copy(update={"passages": [passage]})
        return Pieces(pieces=[longer, *answer.pieces[1:]])

    world.model.answers[Pieces] = long
    create(world.workspace(), MONDAY)
    assert len(states(world)) == 2 + 3 + 5


def test_the_owners_private_samples_reach_the_model(world: World) -> None:
    world.store.write(SAMPLES, b"I write like this.")
    create(world.workspace(), MONDAY)
    assert "I write like this." in world.model.asked[-1].evidence


def test_samples_are_saved_with_a_command(
    monkeypatch: pytest.MonkeyPatch, world: World, tmp_path: Path
) -> None:
    monkeypatch.setattr(commands, "open_workspace", lambda _mode: world.workspace())
    mine = tmp_path / "mine.md"
    mine.write_text("Like this.")
    assert main(["drafts", "samples", str(mine)]) == 0
    assert world.store.text(SAMPLES) == "Like this."
    assert main(["drafts", "samples", str(tmp_path / "absent")]) == 1


def test_a_script_has_seven_hooks_and_two_favourites(world: World) -> None:
    idea = edition_ideas(world.workspace(), MONDAY).ideas[0]
    writer = writer_for(world.workspace(), MONDAY)
    writer.script("script-1", idea.model_dump(mode="json"), Language.HINGLISH, idea.audience)
    text = world.store.text(f"drafts/{MONDAY}/script-1-v1.md")
    assert text.count("(recommended)") == 2
    assert text.count("- Made-up first line") == 7
    with pytest.raises(OwnerError, match="directly"):
        writer.revise("script-1", "shorter")


def test_an_invented_experience_is_caught_in_titles_and_questions_too(world: World) -> None:
    def invented(request: Request[Script]) -> Script:
        change = {"title": "I tested it for a week", "question": "I built one. Would you?"}
        return made_up(Script, request).model_copy(update=change)

    world.model.answers[Script] = invented
    idea = edition_ideas(world.workspace(), MONDAY).ideas[0]
    writer = writer_for(world.workspace(), MONDAY)
    writer.script("script-1", idea.model_dump(mode="json"), Language.ENGLISH, idea.audience)
    text = world.store.text(f"drafts/{MONDAY}/script-1-v1.md")
    assert "I tested" not in text and "I built" not in text
    assert "Would you?" in text


def test_a_script_with_nothing_supported_is_not_saved(world: World) -> None:
    def empty(request: Request[Script]) -> Script:
        wrong = [Passage(text="It costs 987 dollars", claim_ids=[])]
        return made_up(Script, request).model_copy(update={"passages": wrong})

    world.model.answers[Script] = empty
    idea = edition_ideas(world.workspace(), MONDAY).ideas[0]
    writer = writer_for(world.workspace(), MONDAY)
    with pytest.raises(OwnerError, match="could be supported"):
        writer.script("script-1", idea.model_dump(mode="json"), Language.ENGLISH, idea.audience)


def test_what_a_model_wrote_never_counts_as_the_owners_words(world: World) -> None:
    create(world.workspace(), MONDAY)
    writer = writer_for(world.workspace(), MONDAY)
    path = f"drafts/{MONDAY}/x-1-v1.txt"
    placeholder = "\n[Your take: I tested it]"
    world.store.files[path] += placeholder.encode()
    writer.revise("x-1", "Shorter")
    assert "I tested" not in writer.notes
    world.store.files[f"drafts/{MONDAY}/x-2-v1.txt"] += b"\nI tested it on Monday."
    writer.revise("x-2", "Shorter")
    assert "I tested it on Monday." in writer.notes


def test_paragraphs_without_a_source_are_listed(world: World) -> None:
    create(world.workspace(), MONDAY)
    overview = world.store.text(f"drafts/{MONDAY}/overview.md")
    assert "No source is given" in overview
    assert "- What would you try first?" in overview


def test_wrong_hooks_are_sent_back(world: World) -> None:
    def wrong(request: Request[Script]) -> Script:
        return made_up(Script, request).model_copy(update={"best_hooks": ["Something else"]})

    world.model.answers[Script] = wrong
    idea = edition_ideas(world.workspace(), MONDAY).ideas[0]
    writer = writer_for(world.workspace(), MONDAY)
    writer.script("script-1", idea.model_dump(mode="json"), Language.ENGLISH, idea.audience)
    assert "copied from the list" in world.model.asked[-1].instructions


def test_without_an_edition_the_owner_is_told_what_to_do() -> None:
    with pytest.raises(OwnerError, match="saket research run"):
        chosen_batch(World().workspace(), None)


def test_length_on_x_counts_wide_letters_twice() -> None:
    assert x_length("abc") == 3
    assert x_length("\u0928\u092e\u0938\u094d\u0924\u0947") == 6
    assert x_length("\U0001f600") == 2


def test_names_can_be_logged_and_sentences_cannot() -> None:
    assert PublicId("linkedin-2") == "linkedin-2"
    with pytest.raises(ValueError, match="made"):
        PublicId("A private headline")


def test_private_text_is_not_printed_on_github(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    show_private("mine")
    assert capsys.readouterr().out == "mine\n"
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    with pytest.raises(OwnerError):
        show_private("mine")


def test_every_command_runs_offline(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], world: World
) -> None:
    monkeypatch.setattr(commands, "open_workspace", lambda _mode: world.workspace())
    assert main(["drafts", "create", "--after-research"]) == 0
    claim = next(iter(batch_material(world.store, MONDAY).claims))
    for words in (
        ["script", "2", "--language", "hindi"],
        ["revise", "x-2", "Make it shorter"],
        ["correct", claim, "--withdraw"],
        ["list"],
        ["show", "x-2"],
    ):
        assert main(["drafts", *words]) == 0
    shown = capsys.readouterr().out
    assert "newsletters=2 linkedin_posts=4 x_posts=6 wanted=12" in shown
    assert "name=x-2 version=2" in shown
    assert main(["drafts", "script", "99"]) == 1
    assert main(["drafts", "correct", claim, "--text", " "]) == 1
    assert main(["drafts", "show", "nothing"]) == 1


def test_only_a_claim_can_be_corrected(world: World) -> None:
    """A source has an ID in the same file. Blank lines after an edit do no harm."""
    path = f"editions/{MONDAY}/sources.jsonl"
    world.store.files[path] += b"\n\n"
    source = json.loads(world.store.text(path).splitlines()[0])
    with pytest.raises(OwnerError, match="no claim"):
        correct(world.workspace(), MONDAY, source["id"], "")
    claim = source["claims"][0]["id"]
    correct(world.workspace(), MONDAY, claim, "")
    assert isinstance(said_elsewhere(world.workspace(), MONDAY, claim), list)
