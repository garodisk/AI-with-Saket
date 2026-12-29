"""Following an article to the page its news came from."""

from typing import Any

from saket_os.evidence import Access, Source, SourceKind, source_id
from saket_os.made_up.pages import MadeUpWeb
from saket_os.providers import Request
from saket_os.research.answers import Event, FirstPages, Selection
from saket_os.research.first_sources import FirstSources, find_first_sources
from saket_os.research.steps import Read
from saket_os.web import Link, Page, PageError, links_in
from tests.test_research import FOLDER, run
from tests.world import World

NEWS = "https://paper.test/story"
MAKER = "https://maker.test/launch"
WORDS = "The maker says that Lantern 3 reads forty pages in a minute on a normal laptop. " * 6


def html(body: str, title: str = "A page") -> bytes:
    head = f"<html><head><title>{title}</title></head><body>"
    return f"{head}<article><h1>{title}</h1>{body}</article></body></html>".encode()


class Pages:
    def __init__(self, pages: dict[str, bytes]) -> None:
        self.pages, self.asked = pages, list[str]()

    def get(self, url: str) -> Page:
        self.asked.append(url)
        if url not in self.pages:
            raise PageError("it answered with HTTP 403")
        return Page(url, self.pages[url])


def article(url: str = NEWS) -> Source:
    return Source(
        id=source_id(url),
        url=url,
        title="Lantern 3 is out",
        publisher="Paper",
        author="",
        published=None,
        observed=World().now(),
        kind=SourceKind.NEWS,
        access=Access.FULL_TEXT,
        text=WORDS,
    )


def find(
    model: Any, links: list[str], pages: dict[str, bytes], most: int = 2
) -> tuple[FirstSources, Pages]:
    read = Read(
        sources=[article()],
        events=[[source_id(NEWS)]],
        gaps=[],
        links={source_id(NEWS): [Link(words="the announcement", url=url) for url in links]},
    )
    event = Event(title="Lantern 3", why_it_matters="", headline_ids=[source_id(NEWS)])
    web = Pages(pages)
    chosen = Selection(events=[event])
    return find_first_sources(model, web, chosen, read, most, 12000, World().now()), web


def test_only_links_inside_the_article_to_other_sites_are_kept() -> None:
    body = (
        f"<p>{WORDS} See <a href='{MAKER}?utm_source=x'>the announcement</a>, "
        "<a href='https://www.paper.test/older'>our older story</a> and "
        "<a href='https://pictures.test/a.png'>a picture</a>. More words follow here.</p>"
    )
    page = Page("https://paper.test/story", html(body))
    assert links_in(page) == [Link(words="the announcement", url=MAKER)]


def test_the_makers_page_is_read_and_becomes_a_source() -> None:
    model = World().model
    found, _ = find(model, [MAKER], {MAKER: html(f"<p>{WORDS}</p>", "Lantern 3 by its maker")})
    [page] = found.pages[0]
    assert (page.url, page.kind, page.access) == (MAKER, SourceKind.ORIGIN, Access.FULL_TEXT)
    assert page.title == "Lantern 3 by its maker"
    assert "forty pages" in page.text


def test_a_model_can_only_choose_links_that_the_article_has() -> None:
    model = World().model
    model.answers[FirstPages] = FirstPages(link_ids=["9-9", "https://evil.test/", "1-1"])
    found, web = find(model, [MAKER], {MAKER: html(f"<p>{WORDS}</p>")})
    assert web.asked == [MAKER]
    assert [page.url for page in found.pages[0]] == [MAKER]


def test_no_more_pages_are_opened_for_a_story_than_allowed() -> None:
    model = World().model
    links = [f"https://maker.test/{number}" for number in range(5)]
    model.answers[FirstPages] = FirstPages(link_ids=[f"1-{n}" for n in range(1, 6)])
    _, web = find(model, links, {url: html(f"<p>{WORDS}</p>") for url in links})
    assert sorted(web.asked) == links[:2]


def test_a_page_that_cannot_be_read_is_not_a_source() -> None:
    found, web = find(World().model, [MAKER], {})
    assert web.asked == [MAKER]
    assert found.pages == {}


def test_nothing_is_asked_when_there_is_nothing_to_choose_from() -> None:
    model = World().model
    social = ["https://x.com/a/status/1", "https://m.youtube.com/watch?v=1", NEWS]
    find(model, social, {})
    assert not any(request.output is FirstPages for request in model.asked)


class Linked:
    """The made-up site, where every article links to the maker's page."""

    def get(self, url: str) -> Page:
        if url == MAKER:
            return Page(url, html(f"<p>{WORDS}</p>", "Lantern 3 by its maker"))
        page = MadeUpWeb(World().now).get(url)
        link = f"<p>Read <a href='{MAKER}'>the announcement</a> by its maker today.</p>"
        return Page(url, page.content.replace(b"</article>", f"{link}</article>".encode()))


def test_an_edition_cites_the_first_source_and_counts_it() -> None:
    world = World(web=Linked())
    _, manifest = run(world)
    asked: list[Request[Any]] = [r for r in world.model.asked if r.output is FirstPages]
    assert len(asked) == 1
    assert MAKER in world.store.text(f"{FOLDER}/sources.jsonl")
    line = next(i for i in manifest.coverage.looked if i.where.startswith("First sources"))
    assert (line.found, line.read, line.cited) == (1, 1, 1)
