"""Reports about Instagram from another tool: read, counted once and kept apart from the news."""

import json
import os
from datetime import timedelta
from pathlib import Path

import pytest

from saket_os.evidence import Access, Confidence, SourceKind
from saket_os.inbox.folder import Kind, LocalInbox, kind_of
from saket_os.inbox.settings import load_inbox_settings
from saket_os.inbox.work import Handler, State
from saket_os.research.edition import run_edition
from saket_os.research.instagram import Export, exported_between, names, save_export, sources_in
from saket_os.research.ledger import batch_material
from saket_os.research.settings import load_research_settings, load_sources
from tests.world import World

NOW = World().now()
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


def test_a_post_in_two_files_is_counted_once_with_its_newest_words() -> None:
    world = World()
    link = "https://instagram.com/reel/A1"
    save_export(world.store, f"{link} older words", NOW - timedelta(days=2))
    save_export(world.store, f"{link} newer words", NOW - timedelta(days=1))
    save_export(world.store, "https://instagram.com/reel/OLD", NOW - timedelta(days=30))
    [only] = exported_between(world.store, NOW - timedelta(days=7), NOW, 40)
    assert "newer" in only.text
    assert exported_between(world.store, NOW - timedelta(days=7), NOW, 0) == []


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


def test_the_request_for_another_tool_names_the_accounts() -> None:
    listed = names(load_sources().instagram)
    assert "@vaibhavsisinty" in listed["creators"]
    assert set(listed) == {"creators", "products", "storytelling"}
