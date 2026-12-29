"""Reports about Instagram from another tool: read, counted once and kept apart from the news."""

import json
import os
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

import pytest

from saket_os.cli import main
from saket_os.errors import OwnerError
from saket_os.evidence import Access, Confidence, SourceKind
from saket_os.inbox.folder import Item, Kind, LocalInbox, kind_of
from saket_os.inbox.settings import load_inbox_settings
from saket_os.inbox.work import Handler, State
from saket_os.research import commands
from saket_os.research.answers import FoundPages, Ideas, Newsletter, Report, Trends
from saket_os.research.collect import GapReason
from saket_os.research.edition import Manifest, Outcome, run_edition
from saket_os.research.instagram import (
    Export,
    day_in,
    forget_old_reports,
    names,
    reports_up_to,
    save_export,
    sources_in,
    sources_of,
)
from saket_os.research.ledger import batch_material
from saket_os.research.reports import LABEL
from saket_os.research.settings import load_research_settings, load_sources
from tests.world import World

NOW = World().now()
MONDAY = date(2026, 12, 28)
MARKDOWN = """# Reels this week

## 1. Notes in one tap
- Link: https://www.instagram.com/reel/AAA111/?igsh=zzz
- First words: Stop typing your meeting notes
- Creator: @made.up_creator
- Views: 120000 seen

## 2. A tool for invoices
- Link: https://www.instagram.com/someone/reel/BBB222/
- Creator: @another
- Likes: not visible

## Patterns
- Most videos open with the result.
"""


def export(text: str) -> Export:
    return Export(received=NOW, text=text)


def test_each_post_becomes_one_source_and_the_rest_stays_without_a_link() -> None:
    found = {source.url: source for source in sources_in(export(MARKDOWN))}
    assert set(found) == {
        "https://instagram.com/reel/AAA111",
        "https://instagram.com/reel/BBB222",
        "",
    }
    one = found["https://instagram.com/reel/AAA111"]
    assert one.author == "@made.up_creator"
    assert "120000 seen" in one.text
    assert "invoices" not in one.text
    assert (one.kind, one.access) == (SourceKind.INSTAGRAM, Access.TOOL_EXPORT)
    assert "open with the result" in found[""].text


def test_long_notes_about_the_whole_week_are_split_and_nothing_is_cut() -> None:
    ideas = "\n".join(f"{number}. Idea {number} " + "x" * 300 for number in range(1, 16))
    text = f"# Week\n\n## Summary\n1. Launches led.\n\n## Opportunities\n{ideas}\n"
    found = sources_in(export(text))
    whole = "\n".join(source.text for source in found)
    assert all(f"Idea {number} " in whole for number in range(1, 16))
    assert found[0].text.startswith("## Summary\n1. Launches led.")  # and no empty title
    assert max(len(source.text) for source in found) <= 3000


@pytest.mark.parametrize(
    "text",
    [
        json.dumps(
            {
                "week": "2026-12-28",
                "reels": [
                    {"url": "https://instagram.com/reel/A1", "views": 5},
                    {"url": "https://instagram.com/p/B2", "views": None},
                ],
            }
        ),
        "https://instagram.com/reel/A1\nhttps://www.instagram.com/p/B2/\n",
        "| Link | Views |\n| https://instagram.com/reel/A1 | 5 |\n| https://instagram.com/p/B2 | |",
    ],
)
def test_json_plain_links_and_tables_are_read_too(text: str) -> None:
    urls = {source.url for source in sources_in(export(text)) if source.url}
    assert urls == {"https://instagram.com/reel/A1", "https://instagram.com/p/B2"}


def test_a_post_in_two_reports_is_counted_once_with_its_newest_words() -> None:
    world = World()
    link = "https://instagram.com/reel/A1"
    save_export(world.store, f"{link} older words", MONDAY, NOW - timedelta(days=2))
    save_export(world.store, f"{link} newer words", MONDAY, NOW - timedelta(days=1))
    [only] = sources_of(world.store, reports_up_to(world.store, MONDAY, ()))
    assert "newer" in only.text


def test_the_same_words_are_saved_once_whatever_the_file_is_called() -> None:
    world = World()
    assert save_export(world.store, "words", MONDAY, NOW)
    assert not save_export(world.store, "words", MONDAY + timedelta(days=1), NOW)


def test_a_report_is_matched_to_its_week_by_its_day() -> None:
    store = World().store
    for days in (-14, -7, 0, 1):
        save_export(store, f"report {days}", MONDAY + timedelta(days=days), NOW)
    names = reports_up_to(store, MONDAY, ())
    assert [day_in(name) for name in names] == [MONDAY - timedelta(days=7), MONDAY]
    assert reports_up_to(store, MONDAY, names[:1]) == names[1:]
    assert day_in("instagram-research-2026-13-40.md") is None


def test_old_reports_are_emptied_and_not_brought_in_again() -> None:
    store = World().store
    save_export(store, MARKDOWN, MONDAY, NOW)
    forget_old_reports(store, MONDAY + timedelta(days=28))
    assert "made.up_creator" in str(store.files)
    forget_old_reports(store, MONDAY + timedelta(days=29))
    assert "made.up_creator" not in str(store.files)
    assert not save_export(store, MARKDOWN, MONDAY, NOW)


def test_a_google_doc_written_as_markdown_keeps_its_links() -> None:
    text = r"## 1\. Reel" "\n" r"\- Link: [open](https://www.instagram.com/reel/A\_1\-b/)"
    assert [s.url for s in sources_in(export(text))] == ["https://instagram.com/reel/A_1-b"]


@pytest.mark.parametrize(
    ("name", "kind"),
    [
        ("instagram-research-2026-12-28.md", Kind.CREATORS),
        ("Instagram-Research.json", Kind.CREATORS),
        ("instagram-research.mp4", Kind.CLIP),
        ("other.json", Kind.UNSUPPORTED),
        ("my instagram idea.txt", Kind.NOTE),
    ],
)
def test_only_the_agreed_name_is_taken_for_an_export(name: str, kind: Kind) -> None:
    assert kind_of(name) is kind


def test_a_file_in_the_inbox_reaches_the_next_edition_but_never_its_news_or_drafts(
    tmp_path: Path,
) -> None:
    file = tmp_path / "instagram-research-2026-12-28.md"
    file.write_text(MARKDOWN)
    world = World(inbox=LocalInbox(tmp_path))
    an_hour_ago = world.moment.timestamp() - 3600
    os.utime(file, (an_hour_ago, an_hour_ago))
    workspace = world.workspace()
    done = Handler(
        workspace,
        workspace.open_inbox(),
        workspace.speech(),
        load_inbox_settings(),
        load_research_settings(),
    ).run()
    assert done == {State.SAVED_FOR_RESEARCH: 1}
    assert not world.model.asked  # nothing is spent, and no draft is written
    world.pass_time(minutes=5)
    _, manifest = run_edition(world.workspace(), load_research_settings(), load_sources())
    folder = f"editions/{manifest.edition}"
    report = world.store.text(f"{folder}/research.md")
    news, _, creators = report.partition("## How creators present AI on Instagram")
    assert "instagram.com" not in news
    assert "https://instagram.com/reel/AAA111" in creators
    assert "instagram.com" not in world.store.text(f"{folder}/newsletter.md")
    assert "instagram.com" in world.store.text(f"{folder}/sources.jsonl")
    saved = json.loads(world.store.text(f"{folder}/state/main-instagram-claims-1.json"))["claims"]
    assert {claim["confidence"] for claim in saved} == {Confidence.LOW}
    for_drafts = batch_material(world.store, manifest.edition)
    assert SourceKind.INSTAGRAM not in {source.kind for source in for_drafts.sources.values()}


# Reports from a folder in Drive


@dataclass
class Folder:
    """The folder another tool saves to."""

    files: dict[str, str] = field(default_factory=dict)
    error: Exception | None = None
    fetched: list[str] = field(default_factory=list)

    def items(self) -> list[Item]:
        if self.error:
            raise self.error
        return [
            Item(
                place=name,
                name=name,
                kind=kind_of(name),
                size=len(text),
                changed=NOW - timedelta(hours=1),
                fingerprint=name,
            )
            for name, text in self.files.items()
        ]

    def fetch(self, item: Item, to: Path) -> None:
        self.fetched.append(item.name)
        to.write_text(self.files[item.place])


REPORT = "instagram-research-2026-12-28.md"
SETTINGS = load_research_settings()


def run(world: World) -> tuple[Outcome, Manifest]:
    return run_edition(world.workspace(), SETTINGS, load_sources())


def test_the_weeks_report_is_brought_in_and_its_practice_file_is_not() -> None:
    folder = Folder({REPORT: MARKDOWN, "instagram-research-test.md": "TRYING OUT", "a.txt": "no"})
    world = World(reports=folder)
    outcome, manifest = run(world)
    assert outcome is Outcome.DELIVERED
    assert folder.fetched == [REPORT]
    assert len(manifest.instagram_files) == 1
    report = world.store.text("editions/2026-12-28/research.md")
    assert "https://instagram.com/reel/AAA111" in report
    assert "Nothing in them was checked" in report
    assert LABEL not in {gap.source for gap in manifest.gaps}
    assert run(world)[0] is Outcome.ALREADY_DELIVERED
    assert "TRYING OUT" not in str(world.store.files)


def test_a_late_report_joins_the_same_edition_once() -> None:
    world = World(reports=Folder())
    _, manifest = run(world)
    assert LABEL in {gap.source for gap in manifest.gaps}
    before = dict(manifest.files)
    world.pass_time(hours=2)
    world.reports.files[REPORT] = MARKDOWN
    outcome, manifest = run(world)
    assert outcome is Outcome.LATE_ADDITIONS
    folder = "editions/2026-12-28"
    assert "reel/AAA111" in world.store.text(f"{folder}/instagram-additions.md")
    assert {name: manifest.files[name] for name in before} == before
    assert run(world)[0] is Outcome.ALREADY_DELIVERED
    assert len(world.mail.sent) == 1
    world.pass_time(days=7)  # and next week doesn't use it again
    _, following = run(world)
    assert (following.edition, following.instagram_files) == ("2027-01-04", [])


@pytest.mark.parametrize(
    ("folder", "reason"),
    [
        (Folder(error=OwnerError("not shared")), GapReason.PROVIDER_FAILED),
        (Folder({REPORT: "x" * 200_000}), GapReason.UNREADABLE),
        (Folder(), GapReason.NOT_THERE),
    ],
)
def test_a_report_that_cannot_be_used_is_a_gap_and_nothing_more(
    folder: Folder, reason: GapReason
) -> None:
    outcome, manifest = run(World(reports=folder))
    assert outcome is Outcome.DELIVERED
    assert [gap.reason for gap in manifest.gaps if gap.source == LABEL] == [reason]


def test_a_report_gives_leads_and_presentation_but_never_evidence() -> None:
    world = World(reports=Folder({REPORT: MARKDOWN}))
    run(world)
    asked = {request.output: json.loads(request.evidence or "{}") for request in world.model.asked}
    assert any("invoices" in lead for lead in asked[FoundPages]["leads"])
    assert asked[Ideas]["presentation"]
    news = [r for r in world.model.asked if r.output in {Report, Newsletter, Trends}]
    without = [r for r in news if "instagram" not in (r.evidence or "")]
    assert len(without) == len(news) - 1  # only the part about creators


def test_the_words_of_other_peoples_posts_go_once_the_edition_is_delivered() -> None:
    world = World(reports=Folder({REPORT: MARKDOWN}))
    run(world)
    assert (
        json.loads(world.store.text("editions/2026-12-28/state/main-instagram.json"))["sources"]
        == []
    )


def test_a_report_on_this_computer_can_be_looked_at_and_imported(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    world = World()
    monkeypatch.setattr(commands, "open_workspace", lambda _mode: world.workspace())
    assert main(["research", "instagram-look"]) == 1
    file = tmp_path / REPORT
    file.write_text(MARKDOWN)
    assert main(["research", "instagram-import", str(file)]) == 0
    assert "new=1 posts=2" in capsys.readouterr().out
    assert main(["research", "instagram-import", str(file)]) == 0
    assert "new=0" in capsys.readouterr().out
    assert main(["research", "instagram-import", "absent.md"]) == 1
    world.reports = Folder({REPORT: MARKDOWN, "instagram-research-test.md": "x"})
    assert main(["research", "instagram-look"]) == 0
    assert "files=2 for_an_edition=1" in capsys.readouterr().out
    assert len(run(world)[1].instagram_files) == 1


def test_the_request_for_another_tool_names_the_accounts() -> None:
    listed = names(load_sources().instagram)
    assert "@vaibhavsisinty" in listed["creators"]
    assert set(listed) == {"creators", "products", "storytelling"}
