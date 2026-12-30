"""Gathers headlines from feeds. No model is involved."""

import calendar
import html
import re
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, timedelta
from enum import StrEnum
from urllib.parse import urlsplit

import feedparser
from pydantic import Field

from saket_os.evidence import Record, SourceKind, source_id
from saket_os.research.settings import Feed
from saket_os.store import Store, load, save
from saket_os.web import PageError, Web, canonical_url

FOLDER = "collection"
PROGRESS = f"{FOLDER}/progress.json"
# Feeds publish late and change dates, so each collection looks back over the end of the last.
OVERLAP = timedelta(hours=12)
SNIPPET_CHARACTERS = 400


class GapReason(StrEnum):
    UNREADABLE = "couldn't be read"
    EMPTY = "had nothing at all, which usually means it is broken"
    TOO_SHORT = "no longer listed the start of the period, so older items may be missing"
    SWITCHED_OFF = "is switched off in the settings"
    NO_CREDENTIAL = "has no credential"
    PROVIDER_FAILED = "couldn't be used"
    NOTHING_FOUND = "found nothing for this period"
    NOT_THERE = "wasn't there yet. Run the same command later to add it"


class Gap(Record):
    source: str
    reason: GapReason


class Candidate(Record):
    id: str
    url: str
    title: str
    publisher: str
    author: str
    published: datetime
    observed: datetime
    kind: SourceKind
    snippet: str


class Collection(Record):
    items: list[Candidate]


class Progress(Record):
    """How far each feed has been read. A feed that fails keeps its old time."""

    covered_until: dict[str, datetime] = Field(default_factory=dict)


class Collected(Record):
    items: list[Candidate]
    gaps: list[Gap]
    feeds_read: int


def _plain(text: str, limit: int) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", text))).strip()[:limit]


def _moment(entry: feedparser.FeedParserDict) -> datetime | None:
    parsed = entry.get("published_parsed") or entry.get("updated_parsed")
    return datetime.fromtimestamp(calendar.timegm(parsed), UTC) if parsed else None


def _candidate(entry: feedparser.FeedParserDict, feed: Feed, now: datetime) -> Candidate | None:
    url, title, published = entry.get("link", ""), entry.get("title", ""), _moment(entry)
    address = canonical_url(url)
    if not url.startswith(("https://", "http://")) or not address or not title or not published:
        return None
    return Candidate(
        id=source_id(address),
        url=address,
        title=_plain(title, 300),
        publisher=urlsplit(address).netloc if feed.links_elsewhere else feed.name,
        author=_plain(entry.get("author", ""), 100),
        published=published,
        observed=now,
        kind=feed.kind,
        snippet=_plain(entry.get("summary", ""), SNIPPET_CHARACTERS),
    )


def read_feed(
    web: Web, feed: Feed, since: datetime, now: datetime
) -> tuple[list[Candidate], Gap | None]:
    try:
        parsed = feedparser.parse(web.get(feed.url).content)
    except PageError:
        return [], Gap(source=feed.name, reason=GapReason.UNREADABLE)
    listed = [item for entry in parsed.entries if (item := _candidate(entry, feed, now))]
    if not listed:
        return [], Gap(source=feed.name, reason=GapReason.EMPTY)
    fresh = [item for item in listed if since <= item.published <= now]
    # Every item is newer than the start, so the feed may have dropped some before we looked.
    short = len(fresh) == len(listed) and min(item.published for item in listed) > since
    return fresh, Gap(source=feed.name, reason=GapReason.TOO_SHORT) if short else None


def collect(
    web: Web,
    store: Store,
    feeds: Sequence[Feed],
    since: datetime,
    now: datetime,
    move_on: bool = True,
) -> Collected:
    """Reads every feed from where it was left, and saves what it finds before moving on.

    A quick look back over a few hours doesn't move on, or an edition would miss the days before.
    """
    progress = load(store, PROGRESS, Progress) or Progress()

    def start(feed: Feed) -> datetime:
        reached = progress.covered_until.get(feed.name)
        return reached - OVERLAP if reached else since

    with ThreadPoolExecutor(max_workers=8) as pool:
        answers = list(pool.map(lambda feed: read_feed(web, feed, start(feed), now), feeds))
    found = [item for items, _ in answers for item in items]
    gaps = [gap for _, gap in answers if gap]
    _save(store, found, now.date())
    unread = {gap.source for gap in gaps if gap.reason is not GapReason.TOO_SHORT}
    read = {feed.name: now for feed in feeds if feed.name not in unread}
    if move_on:
        save(store, PROGRESS, Progress(covered_until=progress.covered_until | read))
    return Collected(items=found, gaps=gaps, feeds_read=len(read))


def _path(day: date) -> str:
    return f"{FOLDER}/{day.isoformat()}.json"


def _save(store: Store, found: Sequence[Candidate], day: date) -> None:
    earlier = load(store, _path(day), Collection)
    everything = [*(earlier.items if earlier else []), *found]
    # Best kind last, so that the original source wins over an article that links to it.
    everything.sort(key=lambda item: -PREFERENCE[item.kind])
    items = {item.id: item for item in everything}
    save(store, _path(day), Collection(items=sorted(items.values(), key=lambda i: i.id)))


def collected_between(
    store: Store, since: datetime, until: datetime, now: datetime
) -> list[Candidate]:
    """Everything saved by any collection that was published in the period, once each."""
    items: dict[str, Candidate] = {}
    day = since.astimezone(UTC).date()
    # Up to today: an item can be collected after the period it belongs to.
    while day <= now.astimezone(UTC).date():
        saved = load(store, _path(day), Collection)
        for item in saved.items if saved else []:
            if since < item.published <= until:
                items.setdefault(item.id, item)
        day += timedelta(days=1)
    return sorted(
        items.values(), key=lambda item: (PREFERENCE[item.kind], -item.published.timestamp())
    )


# When there are too many headlines, original sources are kept first.
PREFERENCE = {
    SourceKind.OFFICIAL: 0,
    SourceKind.ORIGIN: 0,
    SourceKind.REPOSITORY: 1,
    SourceKind.RESEARCH: 1,
    SourceKind.VIDEO: 2,
    SourceKind.COMMUNITY: 2,
    SourceKind.NEWS: 3,
    SourceKind.WEB: 3,
    SourceKind.X_POST: 4,
}
