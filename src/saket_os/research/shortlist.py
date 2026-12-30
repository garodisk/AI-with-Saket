"""Decides which headlines the model sees when there are more than it can read. No model does."""

from collections import Counter
from collections.abc import Mapping, Sequence

from saket_os.evidence import SourceKind, mentions
from saket_os.research.collect import PREFERENCE, Candidate
from saket_os.research.settings import Feed, ResearchSettings
from saket_os.research.youtube import ChosenVideos

FAIR_SHARE = 5  # headlines from one source before the others have had their turn
USUAL_PRIORITY = 2


def shortlist(
    items: Sequence[Candidate],
    feeds: Sequence[Feed],
    videos: ChosenVideos,
    settings: ResearchSettings,
    most: int,
) -> list[Candidate]:
    """Every source's newest few first, by priority, and only then the rest of the busy ones."""
    by_name = {feed.name: feed for feed in feeds}
    place = {name: number for number, name in enumerate(videos.ids)}  # most watched first
    seen: Counter[str] = Counter()
    placed = []
    for item in sorted(items, key=lambda i: place.get(i.id, -i.published.timestamp())):
        feed = by_name.get(item.publisher)
        if item.kind is SourceKind.VIDEO and item.id not in place:
            continue
        text = f"{item.title} {item.snippet}"
        if feed and feed.only_ai and not mentions(text, settings.x.ai_words):
            continue
        turn = seen[item.publisher] // FAIR_SHARE
        seen[item.publisher] += 1
        priority = feed.priority if feed else USUAL_PRIORITY
        placed.append(((turn, priority, PREFERENCE[item.kind]), item))
    placed.sort(key=lambda pair: pair[0])  # keeps the order above among equals
    return [item for _, item in placed[:most]]


def about(
    items: Sequence[Candidate], feeds: Sequence[Feed], videos: ChosenVideos
) -> Mapping[str, dict[str, str]]:
    """What the registry knows about each headline's source, for the model that chooses."""
    by_name = {feed.name: feed for feed in feeds}
    known: dict[str, dict[str, str]] = {}
    for item in items:
        facts: dict[str, str] = {}
        if feed := by_name.get(item.publisher):
            facts |= {"who": feed.who, "audience": feed.audience, "language": feed.language}
        if item.id in videos.minutes:
            facts["length"] = f"{videos.minutes[item.id]:.0f} minutes"
        known[item.id] = facts
    return known
