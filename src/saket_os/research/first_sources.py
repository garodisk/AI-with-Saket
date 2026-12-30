"""Follows the news to where it came from: the maker's page, the paper, the text of the law.

Articles link to their sources. Code collects those links, a model may choose among them, and
code opens the pages. A model can't add an address of its own.
"""

from collections.abc import Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, time
from urllib.parse import urlsplit

from saket_os.asking import ask, instructions
from saket_os.evidence import Access, Record, Source, SourceKind, as_material, source_id
from saket_os.providers import Provider, Request
from saket_os.research.answers import FirstPages, Selection
from saket_os.research.steps import SHORTEST_ARTICLE, Read
from saket_os.web import Link, PageError, Web, page_facts, readable_text

MOST_LINKS = 40  # from one page. A newsletter can have hundreds
AT_ONCE = 6
# Posts and videos come in through their own searches, and the others never are a first source.
NOT_PAGES = (
    *("x.com", "t.co", "reddit.com", "redd.it", "linkedin.com", "facebook.com", "instagram.com"),
    *("threads.net", "bsky.app", "tiktok.com", "youtube.com", "spotify.com", "apple.com"),
)


class FirstSources(Record):
    pages: dict[int, list[Source]]  # by the event's place in the list, from 0


def find_first_sources(
    provider: Provider,
    web: Web,
    chosen: Selection,
    read: Read,
    most: int,
    characters: int,
    now: datetime,
) -> FirstSources:
    have = {source.id: source for source in read.sources}
    links: dict[str, tuple[int, Link]] = {}
    material = []
    for number, (event, names) in enumerate(zip(chosen.events, read.events, strict=True)):
        offered = _offered([read.links.get(name, []) for name in names], have)
        if not offered:
            continue
        ids = {f"{number + 1}-{place}": link for place, link in enumerate(offered, start=1)}
        links |= {name: (number, link) for name, link in ids.items()}
        material.append(
            {
                "event": event.title,
                "already_read": [
                    {"title": have[name].title, "address": have[name].url} for name in names
                ],
                "links": [
                    {"id": name, "words": link.words, "address": link.url}
                    for name, link in ids.items()
                ],
            }
        )
    if not material:
        return FirstSources(pages={})
    answer = ask(
        provider,
        Request(
            instructions=instructions("first_sources", most=most),
            evidence=as_material(events=material),
            output=FirstPages,
        ),
        lambda answer: [
            f"{name} isn't a link in the material" for name in answer.link_ids if name not in links
        ],
    )
    wanted: dict[str, tuple[int, Link]] = {}
    for name in answer.data.link_ids:
        if name in links:
            number, link = links[name]
            if sum(event == number for event, _ in wanted.values()) < most:
                wanted.setdefault(source_id(link.url), (number, link))
    with ThreadPoolExecutor(AT_ONCE) as pool:
        opened = list(pool.map(lambda pair: _open(web, pair[1], characters, now), wanted.values()))
    pages: dict[int, list[Source]] = {}
    for (number, _), source in zip(wanted.values(), opened, strict=True):
        if source:
            pages.setdefault(number, []).append(source)
    return FirstSources(pages=pages)


def _offered(groups: Sequence[Sequence[Link]], have: Mapping[str, Source]) -> list[Link]:
    found: dict[str, Link] = {}
    for group in groups:
        useful = [link for link in group if _may_be_a_source(link.url)]
        for link in useful[:MOST_LINKS]:
            if source_id(link.url) not in have:
                found.setdefault(link.url, link)
    return list(found.values())


def _may_be_a_source(url: str) -> bool:
    host = urlsplit(url).hostname or ""
    return not any(host == other or host.endswith(f".{other}") for other in NOT_PAGES)


def _open(web: Web, link: Link, characters: int, now: datetime) -> Source | None:
    """Nothing if the page can't be read: a link alone proves nothing."""
    try:
        page = web.get(link.url)
    except PageError:
        return None
    text = readable_text(page, characters)
    if len(text) < SHORTEST_ARTICLE:
        return None
    title, day = page_facts(page)
    host = urlsplit(link.url).hostname or ""
    return Source(
        id=source_id(link.url),
        url=link.url,
        title=(title or link.words)[:300],
        publisher=host,
        author="",
        published=datetime.combine(day, time(), UTC) if day else None,
        observed=now,
        kind=SourceKind.ORIGIN,
        access=Access.FULL_TEXT,
        text=text,
    )
