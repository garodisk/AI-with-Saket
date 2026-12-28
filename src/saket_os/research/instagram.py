"""Reads what another tool found on Instagram, from a file the owner puts in the inbox.

Nothing here opens Instagram. What the tool wrote is a report about posts, so every number in it
is the tool's word, and the claims from it stay apart from the news.
"""

import json
import re
from datetime import datetime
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


class Export(Record):
    received: datetime
    text: str


def save_export(store: Store, text: str, now: datetime) -> None:
    name = f"{FOLDER}/{now:%Y-%m-%d}-{checksum(text.encode())[:8]}.json"
    save(store, name, Export(received=now, text=text))


def exported_between(store: Store, since: datetime, until: datetime, most: int) -> list[Source]:
    """Each post once, from the newest file that has it."""
    found: dict[str, Source] = {}
    exports = [load(store, f"{FOLDER}/{name}", Export) for name in store.names(FOLDER)]
    for export in sorted(filter(None, exports), key=lambda e: e.received, reverse=True):
        if since < export.received <= until:
            for source in sources_in(export):
                found.setdefault(source.id, source)
    return list(found.values())[:most]


def sources_in(export: Export) -> list[Source]:
    """One source for each post, and one for whatever isn't about a single post."""
    posts: dict[str, list[str]] = {}
    general = []
    for part in _parts(export.text):
        links = {
            f"https://instagram.com/{'p' if m[1] == 'p' else 'reel'}/{m[2]}"
            for m in POST.finditer(part)
        }
        if len(links) == 1:
            posts.setdefault(links.pop(), []).append(part)
        else:
            general.append(part)
    if general:
        posts[""] = general
    return [_source(url, "\n".join(parts), export.received) for url, parts in posts.items()]


def _parts(text: str) -> list[str]:
    """JSON gives one part for each entry. Otherwise a heading, number or table row starts one."""
    try:
        return [_as_lines(entry) for entry in _entries(json.loads(text))]
    except ValueError:
        pass
    parts: list[list[str]] = [[]]
    for line in text.splitlines():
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
