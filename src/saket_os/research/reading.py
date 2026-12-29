"""What the owner should read themselves, in order. It is only in the private PDF."""

from collections import Counter
from collections.abc import Callable, Sequence
from enum import StrEnum

from saket_os.asking import ask, instructions
from saket_os.evidence import (
    Record,
    SourceKind,
    unsupported_numbers,
    without_links,
)
from saket_os.providers import Provider, Request
from saket_os.research.writing import Material

FEWEST, MOST = 5, 12


class Priority(StrEnum):
    FIRST = "first"
    NEXT = "next"
    LATER = "later"


class Reading(Record):
    source_id: str
    priority: Priority
    why: str


class ReadingList(Record):
    items: list[Reading]


ORIGINALS = {
    SourceKind.OFFICIAL,
    SourceKind.REPOSITORY,
    SourceKind.RESEARCH,
    SourceKind.ORIGIN,
}


def readable(material: Material) -> dict[str, str]:
    """What there is to read: no post, no note, nothing without an address."""
    skipped = {SourceKind.X_POST, SourceKind.INSTAGRAM, SourceKind.OWNER}
    return {s.id: s.url for s in material.used if s.url and s.kind not in skipped}


def choose(provider: Callable[[], Provider], material: Material) -> ReadingList:
    known = readable(material)
    fewest = min(FEWEST, len(known))
    support = [f"{claim.text} {claim.quote}" for claim in material.claims.values()]

    def problems(answer: ReadingList) -> list[str]:
        ids = [item.source_id for item in answer.items]
        found = [f"There is no such source to read: {name}" for name in ids if name not in known]
        if len(set(ids)) != len(ids):
            found.append("A source is there twice")
        if not fewest <= len(ids) <= MOST:
            found.append(f"There must be {fewest} to {MOST} sources")
        if loose := sorted(unsupported_numbers("\n".join(i.why for i in answer.items), support)):
            found.append(f"No claim has these figures: {loose}")
        return found

    orders = "\n\n".join(filter(None, [instructions("reading"), material.preferences]))
    request = Request(orders, ReadingList, material.shown())
    answer = without_links(ask(provider(), request, problems).data)
    kept: dict[str, Reading] = {}
    for item in answer.items:
        if item.source_id in known and not unsupported_numbers(item.why, support):
            kept.setdefault(item.source_id, item)
    return ReadingList(items=list(kept.values())[:MOST]) if kept else by_count(material)


def by_count(material: Material) -> ReadingList:
    """Without a model: the originals that most claims rest on."""
    known = readable(material)
    counts = Counter(c.source_id for c in material.claims.values() if c.source_id in known)
    ranked = sorted(
        counts, key=lambda n: (material.sources[n].kind not in ORIGINALS, -counts[n], n)
    )
    return ReadingList(
        items=[
            Reading(
                source_id=name,
                priority=Priority.NEXT,
                why=f"{counts[name]} of this week's claims rest on it.",
            )
            for name in ranked[:MOST]
        ]
    )


def in_order(reading: ReadingList) -> Sequence[Reading]:
    order = list(Priority)
    return sorted(reading.items, key=lambda item: order.index(item.priority))
