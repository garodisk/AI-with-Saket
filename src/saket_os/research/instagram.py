"""Reads what another tool found on Instagram, from a file the owner puts in the inbox.

Nothing here opens Instagram. What the tool wrote is a report about posts, so every number in it
is the tool's word, and the claims from it stay apart from the news.
"""

import json
import re
from collections.abc import Collection, Sequence
from datetime import date, datetime, timedelta
from typing import Any

from saket_os.evidence import Access, Record, Source, SourceKind, source_id
from saket_os.research.settings import InstagramSources
from saket_os.store import Store, checksum, load, save
from saket_os.web import canonical_url

FOLDER = "instagram"
FILE_NAME = re.compile(r"instagram-research.*", re.IGNORECASE)
POST = re.compile(r"https?://(?:www\.)?instagram\.com/(?:[\w.]+/)?(reel|reels|p)/([\w-]+)")
HANDLE = re.compile(r"(?<![\w/@.])@([A-Za-z0-9_](?:[\w.]{0,28}\w)?)")
STARTS_A_PART = re.compile(r"^(#{1,6} |\d+[.)] |\|)")
LONGEST_PART = 3000
KEPT_DAYS = 14  # as far back as an edition may look. Then only the report's name is kept
DAY = re.compile(r"\d{4}-\d{2}-\d{2}")
PRACTICE = re.compile(r"(?<![a-z])test(?![a-z])", re.IGNORECASE)
ESCAPED = re.compile(r"\\([*_{}\[\]()#+\-.!~|>&=`])")  # how Google writes a Doc as Markdown


class Export(Record):
    received: datetime
    text: str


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


def save_export(store: Store, text: str, day: date, now: datetime) -> bool:
    """False if these words are already here, under whatever day."""
    ending = f"-{checksum(text.encode())[:8]}.json"
    if any(name.endswith(ending) for name in store.names(FOLDER)):
        return False
    save(store, f"{FOLDER}/{day}{ending}", Export(received=now, text=text))
    return True


def reports_up_to(store: Store, last: date, used: Collection[str]) -> list[str]:
    """The names of the reports an edition may use: recent, and of a day no other edition had."""
    used_days = {day_in(name) for name in used}
    days = {name: day for name in store.names(FOLDER) if (day := day_in(name))}
    earliest = last - timedelta(days=KEPT_DAYS)
    return [n for n, day in days.items() if earliest < day <= last and day not in used_days]


def sources_of(store: Store, names: Sequence[str]) -> list[Source]:
    """Each post once, from the newest report that has it."""
    found: dict[str, Source] = {}
    exports = [load(store, f"{FOLDER}/{name}", Export) for name in names]
    for export in sorted(filter(None, exports), key=lambda e: e.received, reverse=True):
        for source in sources_in(export):
            found.setdefault(source.id, source)
    return list(found.values())


def forget_old_reports(store: Store, today: date) -> None:
    """Empties old reports: this isn't meant to become a collection of other people's posts."""
    for name in store.names(FOLDER):
        day = day_in(name)
        if day and today - day > timedelta(days=2 * KEPT_DAYS):
            export = load(store, f"{FOLDER}/{name}", Export)
            if export and export.text:
                save(store, f"{FOLDER}/{name}", export.model_copy(update={"text": ""}))


def sources_in(export: Export) -> list[Source]:
    """One source for each post, and one for each section that isn't about a single post."""
    posts: dict[str, list[str]] = {}
    general: list[str] = []
    for part in _parts(export.text):
        links = {
            f"https://instagram.com/{'p' if m[1] == 'p' else 'reel'}/{m[2]}"
            for m in POST.finditer(part)
        }
        if len(links) == 1:
            posts.setdefault(links.pop(), []).append(part)
        else:
            starts = not general or part.startswith("#")
            if starts or len(general[-1]) + len(part) >= LONGEST_PART:
                general.append(part)  # a new section, or more of a long one
            else:
                general[-1] += f"\n{part}"
    about_posts = [_source(url, "\n".join(parts), export.received) for url, parts in posts.items()]
    said = [text for text in general if "\n" in text or not text.startswith("#")]
    return [*about_posts, *(_source("", text, export.received) for text in said)]


def posts_in(text: str) -> int:
    return len({match[2] for match in POST.finditer(ESCAPED.sub(r"\1", text))})


def _parts(text: str) -> list[str]:
    """JSON gives one part for each entry. Otherwise a heading, number or table row starts one."""
    try:
        return [_as_lines(entry) for entry in _entries(json.loads(text))]
    except ValueError:
        pass
    parts: list[list[str]] = [[]]
    for line in ESCAPED.sub(r"\1", text).splitlines():
        has_own_link = POST.search(line) and any(POST.search(other) for other in parts[-1])
        if STARTS_A_PART.match(line) or has_own_link:
            parts.append([])
        parts[-1].append(line)
    joined = ("\n".join(lines).strip() for lines in parts)
    return [part for part in joined if part]


def _entries(value: Any) -> list[Any]:
    if isinstance(value, list):
        return value
    if isinstance(value, dict):
        lists = [item for item in value.values() if isinstance(item, list)]
        rest = {key: item for key, item in value.items() if not isinstance(item, list)}
        return [*(entry for entries in lists for entry in entries), *([rest] if rest else [])]
    return [value]


def _as_lines(entry: Any) -> str:
    if not isinstance(entry, dict):
        return str(entry)
    return "\n".join(f"{key}: {value}" for key, value in entry.items() if value not in (None, ""))


def _source(url: str, text: str, received: datetime) -> Source:
    handle = HANDLE.search(text) if url else None
    return Source(
        id=source_id(url) if url else f"s-{checksum(text.encode())[:10]}",
        url=canonical_url(url) if url else "",
        title=f"Instagram post by @{handle[1]}" if handle else "Notes about Instagram",
        publisher="Instagram",
        author=f"@{handle[1]}" if handle else "",
        published=None,
        observed=received,
        kind=SourceKind.INSTAGRAM,
        access=Access.TOOL_EXPORT,
        text=text[:LONGEST_PART],
    )


def names(accounts: InstagramSources) -> dict[str, str]:
    """The lists of accounts, ready for a prompt."""
    return {
        group: ", ".join(f"@{handle}" for handle in handles)
        for group, handles in accounts.model_dump().items()
    }
