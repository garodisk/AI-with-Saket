"""Reads what another tool found where this program doesn't look: on Instagram, and on X.

Muse reports about Instagram, and Grok about X and the owner's bookmarks. What a tool wrote is a
report about posts, so every number in it is the tool's word.
"""

import json
import re
from collections.abc import Collection, Iterator, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any

from saket_os.evidence import Access, Record, Source, SourceKind, source_id
from saket_os.research.settings import InstagramSources
from saket_os.store import Store, checksum, load, save
from saket_os.web import canonical_url

HANDLE = re.compile(r"(?<![\w/@.])@([A-Za-z0-9_](?:[\w.]{0,28}\w)?)")
STARTS_A_PART = re.compile(r"^(#{1,6} |\d+[.)] |\|)")
HEADING = re.compile(r"^(#{1,6}) +(.*)")
BOOKMARKS = re.compile(r"bookmark", re.IGNORECASE)
IS_BOOKMARKED = re.compile(r"bookmarked|(?:my|your|from|in|the owner's) bookmarks?", re.IGNORECASE)
ONLY_BOOKMARKS = re.compile(r"\W*(?:\w+\W+)?bookmarks?\W*", re.IGNORECASE)
FENCED = re.compile(r"\A\s*(?:[^\n{\[]*\n)?\s*```\w*\n(.*?)\n\s*```\s*\Z", re.DOTALL)
# How many a post has, next to its other numbers. A number alone can be in a heading.
COUNTED = re.compile(
    r"\d[KM]?\W{0,3}(?:likes|views|reposts|retweets|replies|quotes)\b"
    r"|\b(?:likes|views|reposts|retweets|replies|quotes)\W{1,3}\d",
    re.IGNORECASE,
)
LONGEST_HEADING = 80
LONGEST_PART = 3000
KEPT_DAYS = 14  # as far back as an edition may look. Then only the report's name is kept
DAY = re.compile(r"\d{4}-\d{2}-\d{2}")
PRACTICE = re.compile(r"(?<![a-z])test(?![a-z])", re.IGNORECASE)
SLIDES = re.compile(r"\bcarousel\b|\bslides?\b\W*\d", re.IGNORECASE)
ESCAPED = re.compile(r"\\([*_{}\[\]()#+\-.!~|>&=`])")  # how Google writes a Doc as Markdown


@dataclass(frozen=True)
class About:
    """One place that another tool reports on."""

    name: str  # also the folder that keeps its reports
    label: str
    publisher: str
    post_is: str
    kind: SourceKind
    file_name: re.Pattern[str]
    post: re.Pattern[str]


INSTAGRAM = About(
    name="instagram",
    label="Instagram report",
    publisher="Instagram",
    post_is="Instagram post",
    kind=SourceKind.INSTAGRAM,
    file_name=re.compile(r"instagram[-_ ]research.*", re.IGNORECASE),
    post=re.compile(r"https?://(?:www\.)?instagram\.com/(?:[\w.]+/)?(reel|reels|p)/([\w-]+)"),
)
X = About(
    name="x-reports",
    label="X report",
    publisher="X",
    post_is="Post",
    kind=SourceKind.X_POST,
    file_name=re.compile(
        r"(?:x|twitter|grok)[-_ ](?:.*[-_ ])?(?:research|bookmarks).*", re.IGNORECASE
    ),
    post=re.compile(r"https?://(?:www\.|mobile\.)?(?:x|twitter)\.com/(\w{1,15})/status/(\d+)"),
)
EVERY = (INSTAGRAM, X)


def about_what(file_name: str) -> About | None:
    return next((one for one in EVERY if one.file_name.fullmatch(file_name)), None)


class Export(Record):
    received: datetime
    text: str
    bookmarks: bool = False  # the file's name says that it is only about them


def day_in(name: str) -> date | None:
    """The day a report is about, from a name such as instagram-research-2026-12-28.md."""
    for found in DAY.findall(name):
        try:
            return date.fromisoformat(found)
        except ValueError:
            continue
    return None


def is_practice(name: str) -> bool:
    return bool(PRACTICE.search(name))


def save_export(store: Store, about: About, name: str, text: str, day: date, now: datetime) -> bool:
    """False if these words are already here, under whatever day."""
    ending = f"-{checksum(text.encode())[:8]}.json"
    if any(saved.endswith(ending) for saved in store.names(about.name)):
        return False
    export = Export(received=now, text=text, bookmarks=bool(BOOKMARKS.search(name)))
    save(store, f"{about.name}/{day}{ending}", export)
    return True


def reports_up_to(store: Store, about: About, last: date, used: Collection[str]) -> list[str]:
    """The names of the reports an edition may use: recent, and of a day no other edition had."""
    used_days = {day_in(name) for name in used}
    days = {name: day for name in store.names(about.name) if (day := day_in(name))}
    earliest = last - timedelta(days=KEPT_DAYS)
    return [n for n, day in days.items() if earliest < day <= last and day not in used_days]


def sources_of(store: Store, about: About, names: Sequence[str]) -> list[Source]:
    """Each post once, from the newest report that has it."""
    found: dict[str, Source] = {}
    exports = [load(store, f"{about.name}/{name}", Export) for name in names]
    for export in sorted(filter(None, exports), key=lambda e: e.received, reverse=True):
        for source in sources_in(export, about):
            # A bookmark that is in the open part too is no secret.
            if source.id not in found or found[source.id].access is Access.PRIVATE_EXPORT:
                found[source.id] = source
    return list(found.values())


def forget_old_reports(store: Store, today: date) -> None:
    """Empties old reports: this isn't meant to become a collection of other people's posts."""
    for path in [f"{about.name}/{name}" for about in EVERY for name in store.names(about.name)]:
        day = day_in(path)
        if day and today - day > timedelta(days=2 * KEPT_DAYS):
            export = load(store, path, Export)
            if export and export.text:
                save(store, path, export.model_copy(update={"text": ""}))


def sources_in(export: Export, about: About) -> list[Source]:
    """One source for each post, and one for each section that isn't about a single post."""
    posts: dict[str, list[str]] = {}
    bookmarked: dict[str, bool] = {}
    general: list[str] = []
    for part, private in _parts(export.text, about):
        links = {_address(match, about) for match in about.post.finditer(part)}
        if len(links) == 1 or (about is X and links):  # a list of posts on X, one to a line
            for link in links:
                posts.setdefault(link, []).append(part)
                bookmarked[link] = bookmarked.get(link, True) and (private or export.bookmarks)
        elif not (about is X and (private or export.bookmarks)):  # no post, so of no use here
            starts = not general or part.startswith("#")
            if starts or len(general[-1]) + len(part) >= LONGEST_PART:
                general.append(part)  # a new section, or more of a long one
            else:
                general[-1] += f"\n{part}"
    about_posts = [
        _source(about, url, "\n".join(parts), export.received, bookmarked[url])
        for url, parts in posts.items()
    ]
    said = [text for text in general if "\n" in text or not text.startswith("#")]
    return [*about_posts, *(_source(about, "", text, export.received, True) for text in said)]


def _address(match: re.Match[str], about: About) -> str:
    if about is X:
        return f"https://x.com/{match[1]}/status/{match[2]}"
    return f"https://instagram.com/{'p' if match[1] == 'p' else 'reel'}/{match[2]}"


def posts_in(text: str, about: About) -> int:
    return len({match[2] for match in about.post.finditer(ESCAPED.sub(r"\1", text))})


def _parts(text: str, about: About) -> Iterator[tuple[str, bool]]:
    """Each part, and whether it is about the owner's bookmarks.

    JSON gives one part for each entry. Otherwise a heading, number or table row starts one.
    When the shape leaves a doubt, a part counts as private.
    """
    fenced = FENCED.match(text)
    try:
        entries = _entries(json.loads(fenced[1] if fenced else text))
    except (ValueError, RecursionError):
        pass
    else:
        for key, entry in entries:
            yield _as_lines(entry), bool(BOOKMARKS.search(key)) or _tells_of_bookmarks(entry)
        return
    parts: list[list[str]] = [[]]
    for line in ESCAPED.sub(r"\1", text).splitlines():
        has_own_link = about.post.search(line) and any(about.post.search(o) for o in parts[-1])
        if STARTS_A_PART.match(line) or has_own_link or _opens_bookmarks(line, about):
            parts.append([])
        parts[-1].append(line)
    joined = [part for lines in parts if (part := "\n".join(lines).strip())]
    above: dict[int, str] = {}
    headings = [match for part in joined if (match := HEADING.match(part))]
    # A title such as "X research and bookmarks" doesn't make the whole report private.
    several = sum(bool(BOOKMARKS.search(match[2])) for match in headings) > 1
    title = headings[0][0] if several else None
    unmarked = False  # below a line that looks like a heading about bookmarks, but isn't marked
    for part in joined:
        if match := HEADING.match(part):
            unmarked = False
            above = {level: title for level, title in above.items() if level < len(match[1])}
            above[len(match[1])] = "" if match[0] == title else match[2]
        unmarked = unmarked or any(_opens_bookmarks(line, about) for line in part.splitlines())
        private = unmarked or any(BOOKMARKS.search(title) for title in above.values())
        yield part, private or bool(about.post.search(part) and IS_BOOKMARKED.search(part))


def _opens_bookmarks(line: str, about: About) -> bool:
    """Such as "**Your bookmarks**" or "3. Bookmarks:". Only a marked heading ends that part."""
    return (
        bool(BOOKMARKS.search(line))
        and len(line) <= LONGEST_HEADING
        and not line[:1].isspace()  # that belongs to the entry above it
        and not HEADING.match(line)
        and not about.post.search(line)
        and not COUNTED.search(line)
    )


def _tells_of_bookmarks(entry: Any) -> bool:
    """A name with something in it, or words, at any depth."""
    if isinstance(entry, dict):
        return any(
            (BOOKMARKS.search(name) and value) or _tells_of_bookmarks(value)
            for name, value in entry.items()
        )
    if isinstance(entry, list):
        return any(map(_tells_of_bookmarks, entry))
    return isinstance(entry, str) and bool(
        IS_BOOKMARKED.search(entry) or ONLY_BOOKMARKS.fullmatch(entry)
    )


def _entries(value: Any, key: str = "") -> list[tuple[str, Any]]:
    """Every entry, with the names of all the lists and groups it is in."""
    if isinstance(value, list):
        nested = [_entries(entry, key) for entry in value if isinstance(entry, list)]
        plain = [(key, entry) for entry in value if not isinstance(entry, list)]
        return [*plain, *(found for entries in nested for found in entries)]
    if isinstance(value, dict):
        groups = {name: item for name, item in value.items() if _holds_entries(item)}
        rest = {name: item for name, item in value.items() if name not in groups}
        found = [e for name, item in groups.items() for e in _entries(item, f"{key} {name}")]
        return [*found, *([(key, rest)] if rest else [])]
    return [(key, value)]


def _holds_entries(value: Any) -> bool:
    if isinstance(value, dict):
        return any(map(_holds_entries, value.values()))
    return isinstance(value, list)


def _as_lines(entry: Any) -> str:
    if not isinstance(entry, dict):
        return str(entry)
    return "\n".join(f"{key}: {value}" for key, value in entry.items() if value not in (None, ""))


def _is(about: About, url: str, text: str) -> str:
    """A Reel or a carousel, if the address or the notes say so. The two are never compared."""
    if about is INSTAGRAM and "/reel/" in url:
        return "Instagram Reel"
    if about is INSTAGRAM and SLIDES.search(text):
        return "Instagram carousel"
    return about.post_is


def _source(about: About, url: str, text: str, received: datetime, private: bool) -> Source:
    handle = HANDLE.search(text) if url else None
    author = url.split("/")[3] if url and about is X else handle[1] if handle else ""
    return Source(
        id=source_id(url) if url else f"s-{checksum(text.encode())[:10]}",
        url=canonical_url(url) if url else "",
        title=f"{_is(about, url, text)} by @{author}"
        if author
        else f"Notes about {about.publisher}",
        publisher=about.publisher,
        author=f"@{author}" if author else "",
        published=None,
        observed=received,
        kind=about.kind,
        access=Access.PRIVATE_EXPORT if private and about is X else Access.TOOL_EXPORT,
        text=text[:LONGEST_PART],
    )


def names(accounts: InstagramSources) -> dict[str, str]:
    """The lists of accounts, ready for a prompt."""
    return {
        group: ", ".join(f"@{handle}" for handle in handles)
        for group, handles in accounts.model_dump().items()
    }
