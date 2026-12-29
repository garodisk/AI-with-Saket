"""New revisions: only the chosen part is looked at again, and nothing earlier is ever changed."""

import re
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from saket_os.cli import main
from saket_os.drafts.commands import create
from saket_os.errors import OwnerError, ServiceError
from saket_os.evidence import Access
from saket_os.publishing.outdated import withdraw_outdated
from saket_os.publishing.posts import load_queue, save_queue
from saket_os.publishing.prepare import Wanted, check_origin, prepare
from saket_os.publishing.settings import load_publishing_settings
from saket_os.research import commands
from saket_os.research.answers import (
    CarouselIdeas,
    ClaimList,
    Discussions,
    FoundPages,
    FoundPosts,
    Ideas,
    Newsletter,
    Report,
    Summary,
    Trends,
)
from saket_os.research.edition import run_edition
from saket_os.research.ledger import batch_material, correct
from saket_os.research.outside import Export, X, about_what, sources_in
from saket_os.research.refresh import late_reports, ledger_lines, refresh
from saket_os.research.settings import ResearchSettings, load_research_settings, load_sources
from saket_os.research.to_drive import to_drive
from saket_os.research.versions import (
    HISTORY,
    Component,
    Manifest,
    finished,
    latest_delivered,
    load_manifest,
    next_revision,
    use,
)
from saket_os.research.writing import file_problems
from saket_os.research.x_api import Post
from saket_os.settings import RunMode
from saket_os.store import LocalStore
from tests.test_first_sources import Linked
from tests.test_instagram import MARKDOWN, Folder
from tests.test_instagram import REPORT as MUSE
from tests.test_x import post
from tests.world import MemoryStore, PowerCutError, World, paid_x

SETTINGS, SOURCES = load_research_settings(), load_sources()
WEEK = "2026-12-28"
SECOND = f"{WEEK}-r2"
GROK = "x-research-2026-12-28.md"
SAID = "I tested the made-up AI agent PaperKite on 60 receipts and it sorted 57 of them."
SAVED = "Our whole made-up team keeps this private list of prompts for invoices."
FROM_GROK = f"""# X research and bookmarks

People argued about receipts this week.

## What people tried
1. https://x.com/builder/status/71
   Quote: {SAID}

## Your bookmarks
- https://twitter.com/saver/status/72?s=20
  Quote: {SAVED}
"""


@dataclass
class Paid:
    now: datetime
    searches: list[str] = field(default_factory=list)
    refuses: bool = False

    def search(self, query: str, since: datetime, most: int) -> list[Post]:
        if self.refuses:
            raise OwnerError("refused")
        self.searches.append(query)
        when = {"observed": self.now, "published": self.now - timedelta(days=1)}
        return [post("77", SAID, **when)]

    def look_up(self, ids: Sequence[str]) -> list[Post]:
        raise AssertionError(ids)


def edition() -> World:
    made = World(reports=Folder())
    run_edition(made.workspace(), SETTINGS, SOURCES)
    made.pass_time(hours=2)
    made.model.asked.clear()
    return made


def again(world: World, *parts: Component, settings: ResearchSettings = SETTINGS) -> Manifest:
    return refresh(world.workspace(), settings, SOURCES, parts)


def files_of(world: World, name: str) -> dict[str, bytes]:
    start = f"editions/{name}/"
    return {path: text for path, text in world.store.files.items() if path.startswith(start)}


def text(world: World, manifest: Manifest, file: str) -> str:
    return world.store.text(f"editions/{manifest.edition}/{file}")


# What a tool says about X


def sources(words: str, name: str = GROK) -> dict[str, Access]:
    export = Export(received=World().now(), text=words, bookmarks="bookmark" in name)
    return {source.url: source.access for source in sources_in(export, X) if source.url}


def test_a_report_about_x_gives_posts_and_keeps_bookmarks_apart() -> None:
    open_post, saved = "https://x.com/builder/status/71", "https://x.com/saver/status/72"
    both = {open_post: Access.TOOL_EXPORT, saved: Access.PRIVATE_EXPORT}
    assert sources(FROM_GROK) == both
    as_json = (
        f'{{"posts": [{{"url": "{open_post}"}}], "bookmarks": [{{"url": "{saved}"}}], "week": 1}}'
    )
    assert sources(as_json) == both
    assert sources(f'[{{"url": "{saved}", "bookmarked": true}}]') == {saved: Access.PRIVATE_EXPORT}
    assert sources(open_post, "x-bookmarks.md") == {open_post: Access.PRIVATE_EXPORT}
    # A post that is in the open part as well is no secret.
    assert sources(f"{FROM_GROK}\n## More\n- {saved}")[saved] is Access.TOOL_EXPORT


@pytest.mark.parametrize(
    ("name", "label"),
    [
        ("x-research-2026-12-28.md", "X report"),
        ("Grok weekly research 2026-12-28", "X report"),
        ("x-bookmarks-2026-12-28.json", "X report"),
        ("instagram-research-2026-12-28.md", "Instagram report"),
        ("tax-research.md", None),
        ("notes.md", None),
    ],
)
def test_the_name_of_a_file_says_what_it_is_about(name: str, label: str | None) -> None:
    about = about_what(name)
    assert (about.label if about else None) == label


def test_reports_are_the_first_source_and_no_paid_search_runs_by_itself() -> None:
    world = World(reports=Folder({GROK: FROM_GROK}))
    world.x = x = Paid(world.now(), refuses=True)
    _, manifest = run_edition(world.workspace(), SETTINGS, SOURCES)
    asked = {request.output for request in world.model.asked}
    assert not {FoundPosts, Discussions} & asked
    assert not x.searches
    assert not [gap for gap in manifest.gaps if gap.source.startswith("X")]
    assert "People argued about receipts" in str(world.model.asked[0].evidence)
    report = text(world, manifest, "research.md")
    assert "another tool's report gave 2 posts, 1 of them from your bookmarks" in report
    assert SAID not in str(files_of(world, f"{WEEK}/state/main-x-reports.json"))
    # Without a report it is a gap, and still nothing is paid for.
    world.pass_time(days=7)
    _, following = run_edition(world.workspace(), SETTINGS, SOURCES)
    assert "X report" in {gap.source for gap in following.gaps}
    assert not {FoundPosts, Discussions} & {request.output for request in world.model.asked}


def test_bookmarks_reach_the_private_report_and_never_anything_public() -> None:
    world = edition()
    world.reports.files[GROK] = FROM_GROK
    manifest = again(world, Component.X)
    assert SAVED in text(world, manifest, "research.md")
    assert SAVED in text(world, manifest, "sources.jsonl")
    [letter] = [r for r in world.model.asked if r.output is Newsletter]
    assert SAID in str(letter.evidence)
    assert SAVED not in str(letter.evidence)
    batch = batch_material(world.store, manifest.edition)
    assert SAID in str(batch.claims)
    assert SAVED not in str(batch.claims) + str(batch.sources)


# A new look at one part


def test_a_new_look_at_x_repeats_nothing_else_and_leaves_the_old_edition_alone() -> None:
    world = edition()
    before = files_of(world, WEEK)
    world.reports.files[GROK] = FROM_GROK
    manifest = again(world, Component.X)
    assert files_of(world, WEEK) == before
    asked = {request.output for request in world.model.asked}  # no choosing, learning or videos
    assert asked == {ClaimList, Report, Ideas, CarouselIdeas, Summary, Trends, Newsletter}
    assert (manifest.edition, manifest.based_on) == (SECOND, WEEK)
    assert "X report" not in {gap.source for gap in manifest.gaps}
    for file in ("learning.md", "experiments.md"):
        assert text(world, manifest, file).encode() == before[f"editions/{WEEK}/{file}"]
    files = {name: text(world, manifest, name) for name in manifest.files}
    assert file_problems(files) == []
    report = files["research.md"]
    old = before[f"editions/{WEEK}/research.md"].decode()
    assert report.startswith(old[: old.index("\n## Limits")])
    assert "## Added on 2026-12-29: posts on X" in report
    assert "X report wasn't there yet" not in report
    assert len(world.mail.sent) == 1
    assert SAID not in str(files_of(world, f"{SECOND}/state/x-x.json"))


def test_only_the_ideas_rest_on_instagram() -> None:
    world = edition()
    world.reports.files[MUSE] = MARKDOWN
    manifest = again(world, Component.INSTAGRAM)
    asked = {request.output for request in world.model.asked}
    assert asked == {ClaimList, Report, Ideas, CarouselIdeas}
    assert manifest.rewritten == [
        "research.md",
        "sources.jsonl",
        "ideas.json",
        "carousel-ideas.md",
        "carousel-ideas.json",
    ]
    ideas = next(r for r in world.model.asked if r.output is Ideas)
    assert "Stop typing" in str(ideas.evidence)
    assert "Stop typing" not in text(world, manifest, "newsletter.md")


def test_videos_news_and_first_sources_can_each_be_looked_at_alone() -> None:
    world = edition()
    world.pass_time(days=1)
    assert again(world, Component.NEWS).until > finished(world.workspace(), WEEK).until
    world = edition()
    # The edition forgot a video and where its news came from.
    lines = ledger_lines(world.store.text(f"editions/{WEEK}/sources.jsonl"))
    kept = [line for line in lines if line.kind not in ("video", "origin")]
    ledger = "".join(f"{line.model_dump_json()}\n" for line in kept).encode()
    world.store.files[f"editions/{WEEK}/sources.jsonl"] = ledger
    videos = again(world, Component.YOUTUBE)
    assert FoundPages not in {request.output for request in world.model.asked}
    assert "added on 2026-12-29: more from youtube" in text(world, videos, "research.md").lower()
    world.web = Linked()
    first = again(world, Component.FIRST_SOURCES)
    kinds = {line.kind for line in ledger_lines(text(world, first, "sources.jsonl"))}
    assert {"video", "origin"} <= kinds
    assert (first.based_on, first.edition) == (videos.edition, f"{WEEK}-r3")


def test_the_paid_search_runs_only_when_it_is_asked_for() -> None:
    world = edition()
    world.x = Paid(world.now())
    with pytest.raises(OwnerError, match="paid searches are switched off"):
        again(world, Component.X)
    assert not world.x.searches
    settings = paid_x(SETTINGS)
    use = settings.use.model_copy(update={"paid_x_search": False})
    manifest = again(world, Component.X, settings=settings.model_copy(update={"use": use}))
    assert len(world.x.searches) == len(SOURCES.x.plans)
    assert "https://x.com/user77/status/77" in text(world, manifest, "sources.jsonl")


def test_nothing_new_makes_no_edition_and_a_part_that_fails_does_not_stop_the_others() -> None:
    world = edition()
    with pytest.raises(OwnerError, match=f"{WEEK} stays the one that counts"):
        again(world, Component.INSTAGRAM)
    counts = latest_delivered(world.workspace())
    assert counts
    assert counts.edition == WEEK
    world.reports.files[MUSE] = MARKDOWN
    manifest = again(world, Component.X, Component.INSTAGRAM)
    assert manifest.refreshed == [Component.INSTAGRAM]


def test_a_new_look_that_was_interrupted_goes_on_without_paying_twice() -> None:
    settings = paid_x(SETTINGS)
    use_x = settings.model_copy(
        update={"use": settings.use.model_copy(update={"paid_x_search": False})}
    )
    for writes in range(1, 80):
        world = edition()
        old = files_of(world, WEEK)
        world.x = Paid(world.now())
        world.store.stop_after = writes
        try:
            again(world, Component.X, settings=use_x)
        except PowerCutError:
            world.store.stop_after = None
        else:
            break
        manifest = latest_delivered(world.workspace())
        assert manifest
        if manifest.edition == WEEK:
            manifest = again(world, Component.X, settings=use_x)
        report = text(world, manifest, "research.md")
        assert len(world.x.searches) <= len(SOURCES.x.plans) + 1
        assert report.count("## Added on") == 1
        assert text(world, manifest, "sources.jsonl").count("status/77") == 1
        assert files_of(world, WEEK) == old
    else:
        raise AssertionError("it never finished")


def test_the_owners_edits_and_corrections_are_kept() -> None:
    world = edition()
    folder = f"editions/{WEEK}"
    report = world.store.text(f"{folder}/research.md").replace("# Made-up", "# My own words", 1)
    mine = f"{report}\nMine: [a note](https://mine.test/note)\n"
    world.store.files[f"{folder}/research.md"] = mine.encode()
    world.store.files[f"{folder}/learning.md"] = b"My own lesson"
    world.store.files[f"{folder}/newsletter.md"] = b"My own newsletter"
    claim = next(iter(batch_material(world.store, WEEK).claims))
    correct(world.workspace(), WEEK, claim, "")
    world.reports.files[GROK] = FROM_GROK
    manifest = again(world, Component.X)
    new = text(world, manifest, "research.md")
    assert new.startswith("# My own words")
    assert "https://mine.test/note" in new
    assert text(world, manifest, "learning.md") == "My own lesson"
    assert manifest.edits_left_behind == ["newsletter.md"]
    assert world.store.text(f"{folder}/newsletter.md") == "My own newsletter"
    assert "newsletter.md" in world.store.text(HISTORY)
    assert claim not in batch_material(world.store, manifest.edition).claims


def test_a_report_that_came_late_makes_one_revision_without_another_email() -> None:
    world = edition()
    assert late_reports(world.workspace(), SETTINGS, WEEK) == []
    world.reports.files[MUSE] = MARKDOWN
    late = late_reports(world.workspace(), SETTINGS, WEEK)
    assert late == [Component.INSTAGRAM]
    manifest = refresh(world.workspace(), SETTINGS, SOURCES, late)
    assert len(manifest.instagram_files) == 1
    assert late_reports(world.workspace(), SETTINGS, WEEK) == []
    assert len(world.mail.sent) == 1
    world.pass_time(days=7)  # and next week doesn't use it again
    _, following = run_edition(world.workspace(), SETTINGS, SOURCES)
    assert (following.edition, following.instagram_files) == ("2027-01-04", [])
    assert late_reports(world.workspace(), SETTINGS, WEEK) == []


# Which one counts


def test_revisions_are_in_order_and_the_owner_can_go_back() -> None:
    world = edition()
    first = finished(world.workspace(), WEEK)
    for number in (2, 9, 10):
        name = f"{WEEK}-r{number}"
        copy = first.model_copy(update={"edition": name})
        world.store.files[f"editions/{name}/manifest.json"] = copy.model_dump_json().encode()
    assert next_revision(world.workspace(), WEEK) == f"{WEEK}-r11"
    use(world.workspace(), first)
    counts = latest_delivered(world.workspace())
    assert counts
    assert counts.edition == WEEK
    del world.store.files["editions/latest.json"]
    newest = latest_delivered(world.workspace())
    assert newest
    assert newest.edition == f"{WEEK}-r10"


def approved(world: World, *pieces: tuple[str, str]) -> None:
    workspace = world.workspace()
    create(workspace, WEEK)
    queue, channels = load_queue(world.store), load_publishing_settings().channels
    for piece, channel in pieces:
        prepared = prepare(workspace, queue, Wanted(piece, channel, WEEK), channels[channel])
        prepared.approved_code, prepared.approved_at = prepared.code, world.now()
    save_queue(world.store, queue)


def test_an_approval_ends_only_if_what_it_rests_on_was_renewed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("saket_os.publishing.posts.PLACEHOLDER", re.compile("$^"))
    world = edition()
    world.local = tmp_path
    approved(world, ("substack", "substack"), ("x-1", "x"))
    world.reports.files[MUSE] = MARKDOWN
    again(world, Component.INSTAGRAM)
    assert withdraw_outdated(world.workspace()) == 0
    world.reports.files[GROK] = FROM_GROK
    again(world, Component.X)
    assert withdraw_outdated(world.workspace()) == 1
    states = {p.public.channel: bool(p.approved_code) for p in load_queue(world.store).posts}
    assert states == {"substack": False, "x": True}
    [letter] = [p for p in load_queue(world.store).posts if p.public.channel == "substack"]
    assert "research behind this newsletter was renewed" in letter.problem
    with pytest.raises(OwnerError, match="renewed"):
        check_origin(world.workspace(), letter)
    use(world.workspace(), finished(world.workspace(), WEEK))
    check_origin(world.workspace(), letter)  # after going back it stands again


# To Drive


def test_a_practice_edition_and_its_revision_move_to_drive_without_replacing_anything() -> None:
    practice, drive = edition(), World()
    to_drive(practice.store, drive.workspace(), SETTINGS, SOURCES, WEEK)
    assert len(drive.mail.sent) == 1
    with pytest.raises(OwnerError, match=f"already has that edition, as {WEEK}"):
        to_drive(practice.store, drive.workspace(), SETTINGS, SOURCES, WEEK)
    drive.store.files[f"editions/{WEEK}/research.md"] = b"My own words"
    practice.reports.files[GROK] = FROM_GROK
    newer = again(practice, Component.X)
    moved = to_drive(practice.store, drive.workspace(), SETTINGS, SOURCES, newer.edition)
    assert (moved.edition, moved.based_on, moved.mode) == (SECOND, WEEK, RunMode.PRODUCTION)
    assert drive.store.text(f"editions/{WEEK}/research.md") == "My own words"
    assert len(drive.mail.sent) == 1
    counts = latest_delivered(drive.workspace())
    assert counts
    assert counts.edition == SECOND


def test_a_revision_moves_as_the_weeks_edition_if_drive_has_none() -> None:
    practice, drive = edition(), World()
    practice.reports.files[GROK] = FROM_GROK
    newer = again(practice, Component.X)
    drive.mail.error = ServiceError("Gmail", "refused the request", 403)
    with pytest.raises(ServiceError):
        to_drive(practice.store, drive.workspace(), SETTINGS, SOURCES, newer.edition)
    drive.store.files[f"editions/{WEEK}/research.md"] = b"My own words"
    drive.mail.error = None
    to_drive(practice.store, drive.workspace(), SETTINGS, SOURCES, newer.edition)
    assert drive.store.text(f"editions/{WEEK}/research.md") == "My own words"
    assert len(drive.mail.sent) == 1
    moved = load_manifest(drive.workspace(), WEEK)
    assert moved
    assert moved.based_on == ""


def test_only_a_finished_edition_moves_to_drive() -> None:
    with pytest.raises(OwnerError, match="no practice edition"):
        to_drive(MemoryStore(), World().workspace(), SETTINGS, SOURCES, WEEK)


# At the keyboard


def test_the_commands_say_what_changed_and_what_it_may_cost(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    world = edition()
    world.x = Paid(world.now())
    opened = replace(world.workspace(), local=LocalStore(tmp_path))
    monkeypatch.setattr(commands, "open_workspace", lambda _mode: opened)
    assert main(["research", "refresh", "x", "--paid", "--estimate"]) == 0
    assert "- X API: $1.29" in capsys.readouterr().out
    assert not world.x.searches
    assert main(["research", "refresh", "youtube", "--paid"]) == 1
    world.store.files[f"editions/{WEEK}/newsletter.md"] = b"Mine"
    assert main(["research", "refresh", "x", "--paid"]) == 0
    shown = capsys.readouterr().out
    assert "outcome=refreshed" in shown
    assert f"Your own edits of newsletter.md are only in {WEEK}" in shown
    assert main(["research", "versions"]) == 0
    assert f"{SECOND} (this one counts)" in capsys.readouterr().out
    assert main(["research", "use", WEEK]) == 0
    assert main(["research", "versions"]) == 0
    assert f"{WEEK} (this one counts)" in capsys.readouterr().out
