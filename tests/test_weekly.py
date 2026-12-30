import re
from collections.abc import Sequence
from dataclasses import dataclass, field

import pytest

from saket_os.cli import main
from saket_os.errors import OwnerError, ServiceError
from saket_os.made_up.printer import MadeUpPrinter
from saket_os.markdown import as_html, inline
from saket_os.providers import ProviderError
from saket_os.research import commands
from saket_os.research.edition import MOST_ATTACHED, Run, run_edition
from saket_os.research.ledger import private_material
from saket_os.research.reading import Priority, Reading, ReadingList, by_count, readable
from saket_os.research.versions import Component, finished
from saket_os.research.weekly import highlights
from saket_os.workspace import Workspace
from tests.test_refresh import FROM_GROK, GROK, MUSE, again, edition
from tests.test_refresh import MARKDOWN as FROM_MUSE
from tests.test_research import SETTINGS, SOURCES
from tests.world import World

WEEK = "2026-12-28"
PDF = f"editions/{WEEK}/this-week-in-ai-private-{WEEK}.pdf"


@dataclass
class KeepingPrinter(MadeUpPrinter):
    pages: list[str] = field(default_factory=list)
    error: Exception | None = None
    size: int = 0

    def pdf(self, page: str) -> bytes:
        if self.error:
            raise self.error
        self.pages.append(page)
        return b"%PDF" + b"x" * self.size

    def pngs(self, pages: Sequence[str], width: int, height: int) -> list[bytes]:
        raise AssertionError("the weekly PDF needs no pictures")


def printed(world: World, printer: KeepingPrinter) -> Workspace:
    workspace = world.workspace()
    workspace.printer = lambda: printer
    return workspace


def made(world: World, printer: KeepingPrinter) -> None:
    run_edition(printed(world, printer), SETTINGS, SOURCES)


def without_fonts(page: str) -> str:
    return re.sub(r"@font-face\{[^}]*\}", "", page)


def test_the_pdf_has_every_part_and_loads_nothing_from_outside() -> None:
    world, printer = World(), KeepingPrinter()
    made(world, printer)
    [page] = printer.pages
    body = without_fonts(page).split("<body>")[1]
    for place in ("briefing", "reading", "research", "platforms", "trends", "experiments"):
        assert f'<section id="{place}"' in body
        assert f'href="#{place}"' in body
    for place in ("learning", "ideas", "doubts", "sources"):
        assert f'<section id="{place}"' in body
    assert "<script" not in body
    assert not re.findall(r'(?:src|srcset)="http', page)
    assert "url(http" not in page
    assert "@import" not in page
    assert "charged this month" in body
    assert "Coverage gaps" in body
    assert not re.search(r"\bs-[0-9a-f]{10}", body)  # the program's own IDs are for the files
    assert 'class="cites"' in body


def test_every_source_is_in_the_pdf_with_its_link() -> None:
    world, printer = World(), KeepingPrinter()
    made(world, printer)
    for source in private_material(world.store, WEEK).used:
        assert not source.url or source.url.replace("&", "&amp;") in printer.pages[0]


def test_an_edition_is_still_delivered_without_its_pdf() -> None:
    world, printer = World(), KeepingPrinter(error=OwnerError("Chrome isn't here"))
    made(world, printer)
    assert PDF not in world.store.files
    assert world.mail.attached == [None]
    assert "couldn't be made" in world.mail.sent[0][1]
    assert finished(world.workspace(), WEEK).pdf == ""


def test_a_pdf_that_is_too_large_stays_in_the_folder() -> None:
    world, printer = World(), KeepingPrinter(size=MOST_ATTACHED)
    made(world, printer)
    assert PDF in world.store.files
    assert world.mail.attached == [None]
    assert "too large to attach" in world.mail.sent[0][1]


def test_the_owners_edits_reach_a_new_pdf(monkeypatch: pytest.MonkeyPatch) -> None:
    world, printer = World(), KeepingPrinter()
    made(world, printer)
    world.store.files[f"editions/{WEEK}/trends.md"] = b"# Trends\n\n## My own theme\n\nMy words\n"
    monkeypatch.setattr(commands, "open_workspace", lambda _mode: printed(world, printer))
    asked = len(world.model.asked)
    assert main(["research", "pdf", "--email"]) == 0
    assert "My own theme" in printer.pages[-1]
    assert len(world.model.asked) == asked  # the reading list was kept
    assert len(world.mail.sent) == 2


def test_an_email_is_only_for_production(monkeypatch: pytest.MonkeyPatch) -> None:
    world = edition()

    def practice(_mode: object) -> Workspace:
        workspace = world.workspace()
        workspace.mode = type(workspace.mode).DRY_RUN
        return workspace

    monkeypatch.setattr(commands, "open_workspace", practice)
    sent = len(world.mail.sent)
    assert main(["research", "pdf", "--email"]) == 1
    assert len(world.mail.sent) == sent


def test_a_refresh_gets_a_pdf_of_its_own_and_sends_nothing() -> None:
    world = edition()
    before, sent = world.store.files[PDF], len(world.mail.sent)
    world.reports.files[GROK] = FROM_GROK
    world.reports.files[MUSE] = FROM_MUSE
    manifest = again(world, Component.X, Component.INSTAGRAM)
    name = f"this-week-in-ai-private-{manifest.edition}.pdf"
    assert manifest.pdf == name
    assert f"editions/{manifest.edition}/{name}" in world.store.files
    assert world.store.files[PDF] == before
    assert len(world.mail.sent) == sent
    assert ReadingList not in {request.output for request in world.model.asked}


# The reading list


def chosen(world: World) -> ReadingList:
    workspace = world.workspace()
    run = Run(workspace, SETTINGS, SOURCES, finished(workspace, WEEK), workspace.now(), "again")
    return run.reading(private_material(world.store, WEEK))


def item(name: str, why: str = "A reason") -> Reading:
    return Reading(source_id=name, priority=Priority.FIRST, why=why)


def test_a_reading_list_keeps_only_real_sources_and_real_figures() -> None:
    world = edition()
    good, other, *_ = readable(private_material(world.store, WEEK))
    world.model.answers[ReadingList] = ReadingList(
        items=[item(good), item(good, "Twice"), item("s-0000000000"), item(other, "Saves 73%")]
    )
    assert [i.source_id for i in chosen(world).items] == [good]
    again_asked = world.model.asked[-1].instructions
    for problem in ("no such source", "there twice", "['73']"):
        assert problem in again_asked


def test_without_a_model_the_most_cited_originals_are_listed() -> None:
    world = edition()
    material = private_material(world.store, WEEK)
    world.model.answers[ReadingList] = ProviderError("limit reached")
    assert chosen(world) == by_count(material)
    world.model.answers[ReadingList] = ReadingList(items=[])
    assert chosen(world) == by_count(material)
    assert set(i.source_id for i in by_count(material).items) <= set(readable(material))


# Reading our own files


def test_highlights_are_the_stories_and_their_first_sentence() -> None:
    text = (
        "# This week\n\n## 1. A story\n\n**What changed:** It costs $2.50 now. More follows. "
        "([Site, s-0123456789](https://a.test))\n\n**Try this:** Do it.\n\n"
        "## 2. Another\n\n**What changed:** One line ([Site](https://a.test))\n\n"
        "## Decisions for you\n\n- None\n"
    )
    found = [(h.title, h.point) for h in highlights(text)]
    assert found == [("A story", "It costs $2.50 now."), ("Another", "One line")]
    assert highlights("# Nothing\n") == []


def test_markdown_becomes_only_the_html_we_know() -> None:
    html = as_html(
        "# T\n\nOne **bold** and *soft* `code`\nnext\n\n- a\n- b\n\n1. c\n2. d\n\n> said\n\n---\n\n"
        "| A | B |\n|---|---|\n| 1 | <b> |\n\n![Alt](pictures/a.png)\n"
    )
    assert "<h1>T</h1>" in html
    assert "<strong>bold</strong> and <em>soft</em> <code>code</code><br>next" in html
    assert "<ul><li>a</li><li>b</li></ul>" in html
    assert "<ol><li>c</li><li>d</li></ol>" in html
    assert "<blockquote>said</blockquote>" in html
    assert "<td>&lt;b&gt;</td>" in html
    assert '<figure><img src="pictures/a.png" alt="Alt"></figure>' in html


@pytest.mark.parametrize(
    "text",
    [
        "[x](javascript:alert)",
        "[x](http://a.test)",
        "![x](https://a.test/track.png)",
        '<img src="x">',
    ],
)
def test_an_unsafe_address_stays_plain_text(text: str) -> None:
    html = inline(text)
    assert "<a" not in html
    assert "<img" not in html


def test_a_link_may_have_brackets_in_its_name() -> None:
    html = inline("[[News] A & B](https://a.test/?x=1&y=2)")
    assert html == '<a href="https://a.test/?x=1&amp;y=2">[News] A &amp; B</a>'


def test_a_failing_mail_is_reported_after_the_pdf_is_saved(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    world = edition()
    world.mail.error = ServiceError("Gmail", "refused the request", 403)
    monkeypatch.setattr(commands, "open_workspace", lambda _mode: world.workspace())
    assert main(["research", "pdf", "--email"]) == 1
    assert PDF in world.store.files
