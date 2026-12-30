import json
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from saket_os.cli import main
from saket_os.drafts.book import State, load_book, state_of
from saket_os.drafts.commands import create, writer_for
from saket_os.errors import OwnerError
from saket_os.evidence import Passage
from saket_os.newsletter import commands
from saket_os.newsletter.answers import (
    EmailWords,
    Issue,
    OwnParagraph,
    OwnPart,
    OwnParts,
    PartText,
    Recommended,
    RecommendedList,
    Worth,
)
from saket_os.newsletter.desk import Desk
from saket_os.newsletter.issue import desk_for, write_issue
from saket_os.newsletter.master import PERSPECTIVE, read_parts, with_picture
from saket_os.newsletter.to_drive import newsletter_to_drive
from saket_os.providers import Request
from saket_os.publishing.posts import Queue
from saket_os.publishing.prepare import Wanted, prepare
from saket_os.publishing.settings import load_publishing_settings
from saket_os.research.ledger import batch_material, correct
from saket_os.research.versions import FOLDER, load_manifest, manifest_path
from saket_os.research.weekly import highlights
from saket_os.settings import RunMode
from saket_os.store import save
from saket_os.visuals import commands as visual_commands
from saket_os.visuals.book import load_shelf
from saket_os.visuals.plan import Plan
from tests.test_drafts import MONDAY, world
from tests.world import World, made_up

HOME = f"drafts/{MONDAY}/newsletter"
__all__ = ["world"]  # the fixture

type Run = Callable[..., int]


@pytest.fixture
def run(world: World, monkeypatch: pytest.MonkeyPatch) -> Run:
    for module in (commands, visual_commands):
        monkeypatch.setattr(module, "open_workspace", lambda _mode: world.workspace())
    return lambda *words: main(["newsletter", *words])


def desk(world: World, write: bool = True) -> Desk:
    found = desk_for(world.workspace(), MONDAY)
    if write:
        write_issue(world.workspace(), found)
    return found


def master(world: World) -> dict[str, str]:
    return read_parts(world.store.text(f"{HOME}/newsletter.md"))


def edit(world: World, part: str, change: Callable[[str], str]) -> None:
    path = f"{HOME}/newsletter.md"
    old = master(world)[part]
    assert old
    world.store.files[path] = world.store.text(path).replace(old, change(old)).encode()


def states(world: World) -> set[State]:
    book = load_book(world.store, MONDAY)
    claims = dict(batch_material(world.store, MONDAY).claims)
    return {state_of(world.store, book, draft, claims) for draft in book.drafts}


# The package


def test_one_issue_becomes_a_package_for_each_place(world: World, run: Run) -> None:
    assert run("make") == 0
    files = {n for n in world.store.files if n.startswith(f"{HOME}/v1/")}
    names = {name.removeprefix(f"{HOME}/v1/") for name in files}
    assert names == {
        "newsletter.md",
        "substack.md",
        "substack-paste.html",
        "substack-preview.html",
        "linkedin.md",
        "linkedin-paste.html",
        "linkedin-preview.html",
        "substack-preview.pdf",
        "linkedin-preview.pdf",
        "email.md",
        "how-to-publish.md",
        "images/1-cover-1.png",
        "images/2-diagram-1.png",
    }
    substack, linkedin = (world.store.text(f"{HOME}/v1/{n}.md") for n in ("substack", "linkedin"))
    assert "Made-up work changes" in linkedin and "Made-up work changes" not in substack
    assert "reply with what happened" in substack and "reply with" not in linkedin
    for text in (substack, linkedin):
        assert "](https://" in text and "<!--" not in text and "Subject:" not in text
        assert "](images/2-diagram-1.png)" in text and "## Worth your time" in text
    preview = world.store.text(f"{HOME}/v1/substack-preview.html")
    assert preview.count("data:image/png;base64,") == 2 and "<mark>[Your take:" in preview
    assert "A made-up subject" in preview
    paste = world.store.text(f"{HOME}/v1/linkedin-paste.html")
    assert "[Picture 1 here]" in paste and "[Picture 2 here]" in paste and "<img" not in paste
    steps = world.store.text(f"{HOME}/v1/how-to-publish.md")
    assert "Not ready yet" in steps and "2. `images/2-diagram-1.png`, under" in steps


def test_a_reader_gets_only_published_sources(world: World) -> None:
    path = f"{FOLDER}/{MONDAY}/sources.jsonl"
    lines = [json.loads(line) for line in world.store.text(path).splitlines()]
    for line, kind in zip(lines, ("x_post", "instagram"), strict=False):
        line["kind"] = kind
    lines[2]["access"] = "private_export"
    hidden = [claim["id"] for line in lines[:3] for claim in line["claims"]]
    world.store.files[path] = "\n".join(json.dumps(line) for line in lines).encode()
    desk(world)
    [asked] = [request for request in world.model.asked if request.output is Issue]
    assert hidden
    assert not any(name in asked.evidence for name in hidden)


def test_a_headline_from_a_private_source_does_not_reach_the_writer(world: World) -> None:
    path = f"{FOLDER}/{MONDAY}/executive-summary.md"
    real = [story.title for story in highlights(world.store.text(path))]
    known = json.loads(world.store.text(f"{FOLDER}/{MONDAY}/sources.jsonl").splitlines()[0])["id"]
    link = f"([Paper, {known}](https://example.com/a)"
    summary = (
        f"# Week\n\n## 1. Everyone may read this\n\nYes. {link})\n\n"
        f"## 2. From a private bookmark\n\nNo. {link}; [X, s-0123456789](https://x.com/b))\n\n"
        f"## 3. Heard on Instagram\n\nNo. {link}; the tool's own notes)\n\n"
        "## 4. Resting on nothing\n\nNo.\n"
    )
    world.store.files[path] += f"\n{summary}".encode()
    desk(world)
    [asked] = [request for request in world.model.asked if request.output is Issue]
    assert "Everyone may read this" in asked.evidence
    assert "private bookmark" not in asked.evidence
    assert "Resting on nothing" not in asked.evidence
    assert "Heard on Instagram" not in asked.evidence
    assert real and all(title in asked.evidence for title in real)


def test_nothing_is_written_or_packed_twice(world: World, run: Run) -> None:
    assert run("make") == 0
    asked = len(world.model.asked)
    before = dict(world.store.files)
    assert run("make") == 0
    assert run("pack") == 0
    assert len(world.model.asked) == asked
    assert world.store.files == before
    create(world.workspace(), MONDAY)
    assert all(request.output is not Issue for request in world.model.asked[asked:])


def test_a_picture_that_fails_costs_only_the_picture(
    world: World, run: Run, capsys: pytest.CaptureFixture[str]
) -> None:
    world.model.answers[Plan] = lambda request: made_up(Plan, request).model_copy(
        update={"pages": []}
    )
    assert run("make") == 0
    assert "pictures=0 pictures_missing=2" in capsys.readouterr().out
    del world.model.answers[Plan]
    assert run("make") == 0
    assert "pictures=2 pictures_missing=0" in capsys.readouterr().out


def test_a_picture_the_owner_removed_does_not_come_back(world: World, run: Run) -> None:
    assert run("make") == 0
    edit(world, "deep-dive", lambda text: text.replace("![](diagram-1)", ""))
    assert run("make") == 0
    assert "diagram" not in master(world)["deep-dive"]
    assert f"{HOME}/v2/images/2-diagram-1.png" not in world.store.files
    assert f"{HOME}/v1/images/2-diagram-1.png" in world.store.files


def test_a_new_picture_replaces_the_old_one_in_that_part_only(world: World, run: Run) -> None:
    assert run("make") == 0
    before = master(world)
    assert run("illustrate", "deep-dive", "chart", "--shows", "The two prices") == 0
    after = master(world)
    assert after["deep-dive"].count("![](") == 1 and "![](chart-1)" in after["deep-dive"]
    assert {n for n in after if after[n] != before[n]} == {"deep-dive"}
    assert "The two prices" in world.model.asked[-1].evidence
    assert run("illustrate", "email", "chart") == 1


def test_a_changed_visual_is_used_when_the_issue_is_packed_again(world: World, run: Run) -> None:
    assert run("make") == 0
    assert main(["visuals", "revise", "diagram-1", "Say it differently"]) == 0
    drawn = f"visuals/{MONDAY}/diagram-1/v2/page-1.png"
    world.store.files[drawn] += b"different"  # the made-up printer draws them all alike
    assert run("pack") == 0
    image = f"{HOME}/v2/images/2-diagram-1.png"
    assert world.store.files[image] == world.store.files[drawn]


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        (lambda text: text.replace("diagram-1", "diagram-9"), "no visual with that name"),
        (lambda text: re.sub(r"<!--.*-->", "", text), "lost its marks"),
        (lambda text: text.replace("<!-- story-2 -->", "<!-- story-1 -->"), "same mark"),
        (lambda text: text.replace("# A made-up week in AI", "A week"), "no title"),
    ],
)
def test_a_broken_master_is_explained(
    world: World,
    run: Run,
    capsys: pytest.CaptureFixture[str],
    change: Callable[[str], str],
    reason: str,
) -> None:
    assert run("make") == 0
    path = f"{HOME}/newsletter.md"
    world.store.files[path] = change(world.store.text(path)).encode()
    assert run("pack") == 1
    assert reason in capsys.readouterr().err


def test_a_carousel_does_not_fit_in_a_newsletter(world: World, run: Run) -> None:
    assert run("make") == 0
    assert main(["visuals", "make", "carousel", "--about", "Reading bills"]) == 0
    edit(world, "story-1", lambda text: with_picture(text, "carousel-1"))
    assert run("pack") == 1


# What the owner thinks


def test_only_the_owner_gives_an_opinion(world: World) -> None:
    def opinionated(request: Request[Issue]) -> Issue:
        issue = made_up(Issue, request)
        said = [
            Passage(text="I think this is the best one.", claim_ids=[]),
            Passage(text="My favourite is the first.", claim_ids=[]),
            Passage(text='"I think it is fine," a person said.', claim_ids=[]),
        ]
        return issue.model_copy(update={"opening": [*said, *issue.opening]})

    world.model.answers[Issue] = opinionated
    found = desk(world)
    opening = master(world)["opening"]
    assert "best one" not in opening and "favourite" not in opening
    assert "a person said" in opening
    assert found.writer.dropped == 2
    assert "never gave it" in world.model.asked[-1].instructions
    assert master(world)[PERSPECTIVE].count("[Your take: ") == 1


def test_an_issue_waits_for_the_owners_words_before_it_can_be_published(
    world: World, run: Run
) -> None:
    channel = load_publishing_settings().channels["substack"]
    wanted = Wanted("substack", "substack", MONDAY)
    assert run("make", "--no-pictures") == 0
    with pytest.raises(OwnerError, match="place to fill in"):
        prepare(world.workspace(), Queue(), wanted, channel)
    assert run("take", "I would check 40 documents by hand. Then I would trust it.") == 0
    post = prepare(world.workspace(), Queue(), wanted, channel)
    assert "I would check 40 documents by hand." in post.public.text
    assert post.origin.version == 2


def test_exact_words_need_no_model_and_stay_exact(world: World, run: Run) -> None:
    assert run("make", "--no-pictures") == 0
    asked = len(world.model.asked)
    assert run("take", "it's  messy, and thats fine", "--exact") == 0
    assert len(world.model.asked) == asked
    assert master(world)[PERSPECTIVE].endswith("it's  messy, and thats fine")
    assert "> it's  messy" in world.store.text(f"{HOME}/my-take.md")


WRONG = [
    OwnParagraph(text="I love it, and so will you.", own_words=["everyone should buy it"]),
    OwnParagraph(text="I checked 90 bills.", own_words=["check the total first"]),
    OwnParagraph(text="Check the total. I tested it for weeks.", own_words=["check the total"]),
    OwnParagraph(text="Check the total.", own_words=[]),
    OwnParagraph(text='My boss says "just ship it".', own_words=["check the total"]),
    OwnParagraph(text=" ", own_words=["check the total"]),
]


@pytest.mark.parametrize("wrong", WRONG)
def test_a_polished_take_that_adds_something_gives_way_to_the_owners_words(
    world: World, wrong: OwnParagraph
) -> None:
    found = desk(world)
    world.model.answers[OwnParts] = OwnParts(parts=[OwnPart(part=PERSPECTIVE, paragraphs=[wrong])])
    found.say("i always check the total first")
    assert found.use_takes() == [PERSPECTIVE]
    text = master(world)[PERSPECTIVE]
    assert text.endswith("\n\ni always check the total first")
    assert wrong.text.strip() not in text or not wrong.text.strip()


def test_an_exact_paragraph_must_survive_the_editing(world: World) -> None:
    found = desk(world)
    changed = OwnParagraph(text="Trust, but check.", own_words=["trust but always check"])
    world.model.answers[OwnParts] = OwnParts(
        parts=[OwnPart(part=PERSPECTIVE, paragraphs=[changed])]
    )
    found.say("trust but always check", exact=True)
    found.say("this one can be edited")
    found.use_takes()
    text = master(world)[PERSPECTIVE]
    assert "trust but always check" in text and "Trust, but check." not in text


def test_a_take_on_a_story_stands_in_that_story_and_is_replaced_later(world: World) -> None:
    found = desk(world)
    before = master(world)
    found.say("This one matters to me.", "story-2")
    found.say("Read this week slowly.", "opening")
    assert set(found.use_takes()) == {"story-2", "opening"}
    after = master(world)
    assert after["story-2"] == f"{before['story-2']}\n\n**My take:** This one matters to me."
    assert after["opening-linkedin"].endswith("**My take:** Read this week slowly.")
    assert after["story-1"] == before["story-1"]
    path = f"{HOME}/my-take.md"
    changed = world.store.text(path).replace("This one matters to me.", "It is only noise.")
    world.store.files[path] = changed.encode()
    again = desk(world)
    assert again.use_takes() == ["story-2"]
    assert master(world)["story-2"] == f"{before['story-2']}\n\n**My take:** It is only noise."
    assert again.use_takes() == []


def test_words_go_only_where_they_belong(world: World) -> None:
    found = desk(world)
    for part in ("email", "recommended", "story-9"):
        with pytest.raises(OwnerError, match="Your words can go in: opening"):
            found.say("Something", part)
    with pytest.raises(OwnerError, match="Say what you think"):
        found.say("  ")


def test_words_come_from_a_file_or_the_inbox(world: World, run: Run, tmp_path: Path) -> None:
    assert run("make", "--no-pictures") == 0
    note = tmp_path / "note.txt"
    note.write_text("From my own file.")
    assert run("take", "--file", str(note)) == 0
    world.store.write("inbox/inbox-2026-12-28-abc/original.txt", b"From my phone, on the train.")
    world.store.write("inbox/inbox-2026-12-28-abc/sources.jsonl", b"")
    assert run("take", "--from-inbox", "inbox-2026-12-28-abc") == 0
    text = master(world)[PERSPECTIVE]
    assert "From my own file." in text and "From my phone, on the train." in text
    assert run("take", "--file", str(tmp_path / "absent")) == 1
    assert run("take", "--from-inbox", MONDAY) == 1
    assert run("take") == 1  # nothing new


def test_what_the_owner_said_moves_to_a_renewed_edition(world: World) -> None:
    found = desk(world)
    found.say("Nobody owns the override.")
    found.use_takes()
    newer = f"{MONDAY}-r2"
    manifest = load_manifest(world.workspace(), MONDAY)
    assert manifest
    for name, content in list(world.store.files.items()):
        if name.startswith(f"{FOLDER}/{MONDAY}/"):
            world.store.write(name.replace(MONDAY, newer, 1), content)
    changed = manifest.model_copy(update={"edition": newer, "based_on": MONDAY})
    save(world.store, manifest_path(newer), changed)
    create(world.workspace(), newer)
    text = world.store.text(f"drafts/{newer}/newsletter/newsletter.md")
    assert "Nobody owns the override." in text and "[Your take" not in text

    # An edition between them that never had a newsletter doesn't lose it.
    for name in list(world.store.files):
        if name.startswith(f"drafts/{newer}/"):
            del world.store.files[name]
    third = f"{MONDAY}-r3"
    for name, content in list(world.store.files.items()):
        if name.startswith(f"{FOLDER}/{newer}/"):
            world.store.write(name.replace(newer, third, 1), content)
    save(
        world.store,
        manifest_path(third),
        changed.model_copy(update={"edition": third, "based_on": newer}),
    )
    create(world.workspace(), third)
    text = world.store.text(f"drafts/{third}/newsletter/newsletter.md")
    assert "Nobody owns the override." in text and "[Your take" not in text


def test_pictures_rest_only_on_what_the_newsletter_may_use(world: World, run: Run) -> None:
    ledger = f"{FOLDER}/{MONDAY}/sources.jsonl"
    world.store.files[ledger] = world.store.files[ledger].replace(b'"news"', b'"x_post"', 1)
    found = batch_material(world.store, MONDAY)
    allowed = set(desk(world, write=False).writer.material.claims)
    assert allowed < set(found.claims)
    world.model.asked.clear()
    assert run("make") == 0
    seen = [request.evidence for request in world.model.asked if request.output is Plan]
    assert seen
    for evidence in seen:
        assert set(re.findall(r"c-[0-9a-f]{10}", evidence)) <= allowed


# One part at a time


def test_a_change_to_one_part_leaves_the_rest_and_the_owners_edits(world: World, run: Run) -> None:
    assert run("make") == 0
    edit(world, "story-2", lambda text: f"{text}\n\nI typed this myself, with 77 reasons.")
    before, asked = master(world), len(world.model.asked)
    assert run("revise", "story-1", "Make it shorter") == 0
    after = master(world)
    assert after["story-1"].startswith("## A changed heading\n\n")
    assert {name for name in after if after[name] != before[name]} == {"story-1"}
    assert len(world.model.asked) == asked + 1  # no research, and no picture drawn again
    assert "with 77 reasons" in world.store.text(f"{HOME}/v2/substack.md")
    assert "with 77 reasons" not in world.store.text(f"{HOME}/v1/substack.md")


def test_a_revised_part_keeps_its_picture_and_the_owners_paragraph(world: World, run: Run) -> None:
    assert run("make") == 0
    assert run("take", "Mine stays here.", "--on", "deep-dive") == 0
    assert run("revise", "deep-dive", "Shorter") == 0
    text = master(world)["deep-dive"]
    assert text.count("![](diagram-1)") == 1
    assert text.endswith("**My take:** Mine stays here.")
    assert "Mine stays here." not in json.loads(world.model.asked[-1].evidence)["part"]


def test_every_kind_of_part_can_be_changed(world: World, run: Run) -> None:
    assert run("make", "--no-pictures") == 0
    for part, expected in (
        ("email", "Subject: A changed subject\nPreview: A changed made-up preview"),
        ("title", "# A changed heading"),
        ("recommended", "A changed made-up reason"),
        ("closing", ""),
    ):
        assert run("revise", part, "Change it") == 0
        assert expected in master(world)[part]
    assert "changed heading" not in master(world)["closing"]  # it has none
    assert run("revise", "story-9", "Change it") == 1
    assert run("revise", "story-1", " ") == 1


def test_an_unsupported_change_is_refused_and_nothing_is_lost(world: World) -> None:
    found = desk(world)
    before = master(world)
    wrong = [Passage(text="It costs 987 dollars", claim_ids=[])]
    world.model.answers[PartText] = PartText(heading="H", passages=wrong)
    with pytest.raises(OwnerError, match="stays as it was"):
        found.revise("story-1", "Add the price")
    unknown = Recommended(source_id="s-0", kind=Worth.TOOL, why="Because")
    world.model.answers[RecommendedList] = RecommendedList(items=[unknown])
    with pytest.raises(OwnerError, match="stays as it was"):
        found.revise("recommended", "Add a tool")
    assert master(world) == before


def test_the_perspective_changes_only_with_the_owners_words(world: World) -> None:
    found = desk(world)
    with pytest.raises(OwnerError, match="yours alone"):
        found.revise(PERSPECTIVE, "Write something nice")
    found.say("Check the total first. Then trust it.")
    found.use_takes()
    better = OwnParagraph(text="Check the total first.", own_words=["Check the total first"])
    world.model.answers[OwnParts] = OwnParts(parts=[OwnPart(part=PERSPECTIVE, paragraphs=[better])])
    found.revise(PERSPECTIVE, "Only the first sentence")
    assert master(world)[PERSPECTIVE].endswith("perspective\n\nCheck the total first.")
    invented = OwnParagraph(text="It changed my life.", own_words=["It changed my life"])
    world.model.answers[OwnParts] = OwnParts(
        parts=[OwnPart(part=PERSPECTIVE, paragraphs=[invented])]
    )
    with pytest.raises(OwnerError, match="Yours stays"):
        found.revise(PERSPECTIVE, "More drama")


def test_a_perspective_typed_by_hand_is_not_replaced(
    world: World, run: Run, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run("make", "--no-pictures") == 0
    edit(world, PERSPECTIVE, lambda _text: "## My view\n\nTyped by me.")
    assert run("take", "Something else.") == 0
    assert master(world)[PERSPECTIVE] == "## My view\n\nTyped by me."
    assert "You changed perspective by hand" in capsys.readouterr().out
    assert run("revise", PERSPECTIVE, "Shorter") == 0
    assert "Typed by me." in master(world)[PERSPECTIVE]


def test_a_corrected_fact_marks_the_issue_until_that_part_is_revised(
    world: World, run: Run, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run("make", "--no-pictures") == 0
    [claim] = desk(world).record.parts["story-3"].claims
    correct(world.workspace(), MONDAY, claim, "It makes 20 percent fewer mistakes")
    assert states(world) == {State.OUTDATED}
    assert run("pack") == 0
    assert states(world) == {State.OUTDATED}  # packing again doesn't hide it
    assert run("revise", "story-1", "Shorter") == 0
    assert "A fact in story-3 was corrected" in capsys.readouterr().out
    assert run("revise", "story-3", "Follow the correction") == 0
    assert states(world) == {State.READY}


def test_a_corrected_figure_in_the_subject_or_a_picture_is_named(world: World, run: Run) -> None:
    assert run("make") == 0
    claims = batch_material(world.store, MONDAY).claims
    found = desk(world)
    [claim] = [
        c
        for name in ("story-1", "story-2", "story-3")
        for c in found.record.parts[name].claims
        if "30 percent" in claims[c].text
    ][:1]
    world.model.answers[EmailWords] = EmailWords(subjects=["30 percent fewer"], preview="See why")
    assert run("revise", "email", "Use the figure") == 0
    correct(world.workspace(), MONDAY, claim, "It makes 20 percent fewer mistakes")
    assert "email" in desk(world).outdated()
    world.model.answers[EmailWords] = EmailWords(subjects=["Fewer mistakes"], preview="See why")
    assert run("revise", "email", "Without the figure") == 0
    assert "email" not in desk(world).outdated()

    figure = next(c for c in found.writer.material.claims.values() if "30 percent" in c.text)
    worth = Recommended(
        source_id=figure.source_id, kind=Worth.ARTICLE, why="It has 30 percent fewer"
    )
    world.model.answers[RecommendedList] = RecommendedList(items=[worth])
    correct(world.workspace(), MONDAY, claim, "")
    world.pass_time(hours=1)
    correct(world.workspace(), MONDAY, claim, "It makes 30 percent fewer mistakes")
    fresh = desk(world)
    for part in fresh.record.parts.values():
        part.claims = {}  # nothing else in the issue rests on it
    fresh.revise("recommended", "Say how many")
    assert "recommended" not in desk(world).outdated()
    world.pass_time(hours=1)
    correct(world.workspace(), MONDAY, figure.id, "It makes 20 percent fewer mistakes")
    assert "recommended" in desk(world).outdated()

    picture = load_shelf(world.store, MONDAY).find("cover-1")
    [shown] = picture.latest.claims
    correct(world.workspace(), MONDAY, shown, "It says something else")
    assert "cover-1" in desk(world).outdated()


def test_a_finished_file_changed_by_hand_is_named_and_kept(
    world: World, run: Run, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run("make", "--no-pictures") == 0
    world.store.files[f"{HOME}/v1/substack.md"] += b"\nMine.\n"
    assert run("revise", "title", "Sharper") == 0
    assert "Your changes in v1/substack.md stay there" in capsys.readouterr().out
    assert world.store.text(f"{HOME}/v1/substack.md").endswith("Mine.\n")


def test_too_little_support_makes_no_issue(world: World) -> None:
    def unsupported(request: Request[Issue]) -> Issue:
        issue: Any = made_up(Issue, request)
        wrong = [Passage(text="It costs 987 dollars", claim_ids=[])]
        stories = [story.model_copy(update={"passages": wrong}) for story in issue.stories]
        return issue.model_copy(update={"stories": stories})

    world.model.answers[Issue] = unsupported
    with pytest.raises(OwnerError, match="Too little"):
        desk(world)
    assert f"{HOME}/newsletter.md" not in world.store.files


def test_the_commands_explain_themselves(
    world: World, run: Run, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run("show") == 1
    assert "saket newsletter make" in capsys.readouterr().err
    assert run("make") == 0
    assert run("show") == 0
    shown = capsys.readouterr().out
    assert "deep-dive: " in shown and "Finished: v1" in shown
    with pytest.raises(OwnerError, match="part by part"):
        writer_for(world.workspace(), MONDAY).revise("substack", "Shorter")
    with pytest.raises(OwnerError, match="not from an inbox item"):
        desk_for(world.workspace(), "inbox-2026-12-28-abc")


# To Drive


def in_drive(world: World, name: str = MONDAY) -> World:
    """Another Drive that has the same edition, under this name."""
    drive = World()
    manifest = load_manifest(world.workspace(), MONDAY)
    assert manifest
    save(drive.store, manifest_path(name), manifest.model_copy(update={"edition": name}))
    return drive


def test_a_practice_newsletter_moves_to_drive_with_every_version_and_picture(
    world: World, run: Run
) -> None:
    run("make")
    drive, name = in_drive(world, f"{MONDAY}-r2"), f"{MONDAY}-r2"
    there = f"drafts/{name}/newsletter"
    asked = len(world.model.asked)
    assert newsletter_to_drive(world.store, drive.workspace(), MONDAY) == name
    assert len(world.model.asked) == asked
    for file in [n for n in world.store.files if n.startswith((f"{HOME}/v1/", "visuals/"))]:
        moved = file.replace(MONDAY, name, 1)
        if not file.endswith("visuals.json"):
            assert drive.store.files[moved] == world.store.files[file]
    assert {d.id for d in load_book(drive.store, name).drafts} == {
        "substack",
        "linkedin-newsletter",
    }
    assert f'"batch": "{name}"' in drive.store.text(f"{there}/newsletter.json")

    before = dict(drive.store.files)
    drive.store.write(f"{there}/my-take.md", b"typed in Drive")
    run("take", "I would check who gets told.", "--exact")
    newsletter_to_drive(world.store, drive.workspace(), MONDAY)
    assert drive.store.files[f"{there}/my-take.md"] == b"typed in Drive"
    assert "who gets told" in drive.store.text(f"{there}/v2/substack.md")
    assert all(drive.store.files[n] == before[n] for n in before if "/v1/" in n)


def test_what_the_owner_changed_in_drive_is_not_replaced(world: World, run: Run) -> None:
    run("make")
    drive = in_drive(world)
    newsletter_to_drive(world.store, drive.workspace(), MONDAY)
    path = f"{HOME}/newsletter.md"
    drive.store.files[path] += b"\nMy own last line.\n"
    before = dict(drive.store.files)
    with pytest.raises(OwnerError, match="edited in Drive"):
        newsletter_to_drive(world.store, drive.workspace(), MONDAY)
    assert drive.store.files == before
    with pytest.raises(OwnerError, match="edition in Drive first"):
        newsletter_to_drive(world.store, World().workspace(), MONDAY)
    with pytest.raises(OwnerError, match="no finished practice"):
        newsletter_to_drive(World().store, drive.workspace(), MONDAY)


def test_the_command_copies_from_practice_to_drive(
    world: World, run: Run, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    run("make")
    drive = in_drive(world)
    monkeypatch.setattr(
        commands,
        "open_workspace",
        lambda mode: (world if mode is RunMode.DRY_RUN else drive).workspace(),
    )
    assert run("to-drive", MONDAY) == 0
    assert f"https://drive.test/{HOME}" in capsys.readouterr().out
