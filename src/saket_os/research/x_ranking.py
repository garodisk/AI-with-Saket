"""Puts posts in order with arithmetic, so that the same posts always give the same order.

What X measured and what we work out from it stay apart: a score is ours, never a fact about X.
"""

import math
import re
from collections import Counter
from collections.abc import Collection, Sequence
from datetime import datetime

from saket_os.evidence import Record, normalized
from saket_os.research.settings import XRanking, XWeights
from saket_os.research.x_api import Numbers, Post

TOO_ALIKE = 0.6  # the share of words two posts have in common
YOUNGEST_HOURS = 3  # a post's first minutes say little about its speed
FIRST_HAND = re.compile(
    r"\b(i|we)('ve| have)? (just )?"
    r"(built|tested|tried|made|measured|compared|ran|shipped|automated|switched|used|learned)\b",
    re.IGNORECASE,
)


class Ranked(Record):
    post: Post
    from_open_search: bool
    score: int  # 0 to 100
    parts: dict[str, float]  # each from 0 to 1. A part that can't be worked out is left out


def reactions(numbers: Numbers) -> int | None:
    """Everything people did, with more weight on what takes more effort than a like."""
    weighted = (
        (numbers.likes, 1),
        (numbers.reposts, 2),
        (numbers.replies, 2),
        (numbers.bookmarks, 2),
        (numbers.quotes, 3),
    )
    known = [count * weight for count, weight in weighted if count is not None]
    return sum(known) if known else None


def parts_of(post: Post, now: datetime, ai_words: Collection[str]) -> dict[str, float]:
    parts = {
        "about_ai": min(1.0, _mentions(post.text, ai_words) / 3),
        "substance": _substance(post),
    }
    if post.followers is not None:
        parts["author"] = _log_share(post.followers, 1_000_000)
    done = reactions(post.numbers)
    if done is None:
        return parts
    hours = max(YOUNGEST_HOURS, (now - post.published).total_seconds() / 3600)
    parts["reactions"] = _log_share(done, 20_000)
    parts["speed"] = _log_share(done / hours, 500)
    if post.numbers.views:
        parts["response"] = min(1.0, done / post.numbers.views / 0.05)
    if post.followers is not None:
        # Finds a small account whose post went much further than its own followers.
        parts["beyond_followers"] = min(1.0, done / max(500, post.followers) / 0.05)
    return parts


def score(parts: dict[str, float], weights: XWeights) -> int:
    """An average over the parts that are known, so that a missing number isn't a bad one."""
    each = {name: weight for name, weight in weights.model_dump().items() if name in parts}
    total = sum(each.values())
    return round(100 * sum(parts[name] * each[name] for name in each) / total) if total else 0


def rank(posts: Sequence[tuple[Post, bool]], now: datetime, settings: XRanking) -> list[Ranked]:
    """The best posts, with places kept for accounts nobody listed. Best first."""
    ranked = []
    for post, from_open_search in posts:
        parts = parts_of(post, now, settings.ai_words)
        if parts["about_ai"] and not _mentions(post.text, settings.skip_words):
            total = score(parts, settings.weights)
            ranked.append(
                Ranked(post=post, from_open_search=from_open_search, score=total, parts=parts)
            )
    ranked.sort(key=lambda item: (-item.score, item.post.id))
    found_openly = [item for item in ranked if item.from_open_search]
    chosen: list[Ranked] = []
    _add(chosen, found_openly, settings.least_from_open_search, settings.most_per_author)
    _add(chosen, ranked, settings.most, settings.most_per_author)
    return sorted(chosen, key=lambda item: (-item.score, item.post.id))


def _add(chosen: list[Ranked], items: Sequence[Ranked], up_to: int, per_author: int) -> None:
    taken = {item.post.id for item in chosen}
    authors = Counter(item.post.handle.casefold() for item in chosen)
    for item in items:
        if len(chosen) >= up_to:
            return
        author = item.post.handle.casefold()
        if item.post.id in taken or authors[author] >= per_author:
            continue
        if any(_alike(item.post.text, other.post.text) > TOO_ALIKE for other in chosen):
            continue
        chosen.append(item)
        taken.add(item.post.id)
        authors[author] += 1


def _log_share(value: float, full: float) -> float:
    return min(1.0, math.log1p(value) / math.log1p(full))


def _mentions(text: str, words: Collection[str]) -> int:
    plain = normalized(text)
    return sum(bool(re.search(rf"(?<!\w){re.escape(word)}(?!\w)", plain)) for word in words)


def _substance(post: Post) -> float:
    """Signs that a post shows something, instead of only having an opinion."""
    signs = (
        (0.4, bool(FIRST_HAND.search(post.text))),
        (0.25, bool(post.links)),
        (0.2, bool(re.search(r"\d", post.text))),
        (0.15, len(post.text) > 280),
    )
    return sum(weight for weight, present in signs if present)


def _alike(one: str, other: str) -> float:
    first, second = (set(re.findall(r"\w{3,}", normalized(text))) for text in (one, other))
    return len(first & second) / len(first | second) if first | second else 0.0
