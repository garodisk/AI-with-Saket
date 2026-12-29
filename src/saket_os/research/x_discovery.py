"""Finds posts before the week's stories are chosen: from listed accounts and from all of X.

Each search remembers when it last ran, so that no run pays for the same week twice.
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta

from pydantic import Field

from saket_os.errors import OwnerError
from saket_os.evidence import Access, Record, Source, SourceKind, source_id
from saket_os.research.collect import Candidate, Gap, GapReason
from saket_os.research.settings import XRanking, XSearchPlan, XSources
from saket_os.research.x_api import Numbers, Post, XApi
from saket_os.research.x_ranking import Ranked, rank
from saket_os.safe_log import log_error
from saket_os.store import Store, load, save

SAVED = "x/posts.json"
KEEP = timedelta(days=15)  # the longest an edition looks back, and no longer than we need
EARLY = timedelta(hours=6)  # so that a weekly search isn't missed by a few minutes


class SavedPost(Record):
    post: Post
    found_by: list[str]
    first_found: datetime  # decides its edition: a search can find a post days after it was written


class Saved(Record):
    """Private, and short-lived: X asks that copies don't outlive the use."""

    searched: dict[str, datetime] = Field(default_factory=dict)
    posts: dict[str, SavedPost] = Field(default_factory=dict)


@dataclass(frozen=True)
class Discovery:
    searches: int
    posts_read: int
    gaps: list[Gap]


def discover(
    open_x: Callable[[], XApi],
    store: Store,
    sources: XSources,
    now: datetime,
    most_searches: int | None = None,
    counted_at: datetime | None = None,
) -> Discovery:
    """Runs the searches that are due, longest ago first, and saves after each one.

    An edition gives the end of its period as `counted_at`, so that what it pays for is its own.
    """
    saved = forget_old(store, now)
    never = datetime.min.replace(tzinfo=now.tzinfo)
    due = _due(sources, saved, now)
    due.sort(key=lambda plan: saved.searched.get(plan.name, never))
    try:
        api = open_x()
    except OwnerError as error:
        log_error(error)
        return Discovery(0, 0, [Gap(source="X", reason=GapReason.NO_CREDENTIAL)])
    read = done = 0
    gaps = []
    for plan in due[:most_searches]:
        since = saved.searched.get(plan.name, now - timedelta(days=7))
        try:
            found = api.search(plan.full_query, since, plan.posts)
        except OwnerError as error:
            log_error(error)
            gaps.append(Gap(source=f"X: {plan.name}", reason=GapReason.PROVIDER_FAILED))
            continue
        for post in found:
            earlier = saved.posts.get(post.id)
            names = [*(earlier.found_by if earlier else []), plan.name]
            saved.posts[post.id] = SavedPost(
                post=post,
                found_by=list(dict.fromkeys(names)),
                first_found=earlier.first_found
                if earlier
                else max(post.published, counted_at or now),
            )
        saved.searched[plan.name] = now
        save(store, SAVED, saved)
        read, done = read + len(found), done + 1
    return Discovery(done, read, gaps)


def forget_old(store: Store, now: datetime) -> Saved:
    """Deletes copies that have been kept long enough. Needs neither a credential nor X."""
    saved = load(store, SAVED, Saved) or Saved()
    kept = {n: p for n, p in saved.posts.items() if now - p.post.published < KEEP}
    if len(kept) < len(saved.posts):
        saved.posts = kept
        save(store, SAVED, saved)
    return saved


def searches_due(store: Store, sources: XSources, now: datetime) -> list[XSearchPlan]:
    return _due(sources, load(store, SAVED, Saved) or Saved(), now)


def _due(sources: XSources, saved: Saved, now: datetime) -> list[XSearchPlan]:
    return [plan for plan in sources.plans if _is_due(plan, saved, now)]


def _is_due(plan: XSearchPlan, saved: Saved, now: datetime) -> bool:
    last = saved.searched.get(plan.name)
    return last is None or now - last >= timedelta(days=plan.every_days) - EARLY


def posts_between(store: Store, since: datetime, until: datetime) -> list[Post]:
    saved = load(store, SAVED, Saved) or Saved()
    return [i.post for i in saved.posts.values() if since < i.first_found <= until]


def best_posts(
    store: Store,
    sources: XSources,
    settings: XRanking,
    since: datetime,
    until: datetime,
) -> list[Ranked]:
    listed = {handle.casefold() for watch in sources.watch for handle in watch.handles}
    posts = [
        (post, post.handle.casefold() not in listed) for post in posts_between(store, since, until)
    ]
    return rank(posts, settings)


def numbers_line(numbers: Numbers, observed: datetime) -> str:
    known = [f"{count} {name}" for name, count in numbers.model_dump().items() if count is not None]
    if not known:
        return "X gave no numbers for this post."
    return f"Counted by X on {observed:%Y-%m-%d}: {', '.join(known)}."


def as_source(post: Post) -> Source:
    return Source(
        id=source_id(post.url),
        url=post.url,
        title=f"Post by @{post.handle}",
        publisher="X",
        author=f"@{post.handle}",
        published=post.published,
        observed=post.observed,
        kind=SourceKind.X_POST,
        access=Access.API_POST,
        text=f"{post.text}\n\n{numbers_line(post.numbers, post.observed)}",
    )


def as_candidate(source: Source) -> Candidate:
    """What the model that picks the week's stories sees of a post."""
    said, counted = source.text, ""
    if source.access is Access.API_POST:
        said, _, counted = source.text.rpartition("\n\n")
    return Candidate(
        id=source.id,
        url=source.url,
        title=f"{source.author}: {said[:200]}",
        publisher="X",
        author=source.author,
        published=source.published or source.observed,
        observed=source.observed,
        kind=SourceKind.X_POST,
        snippet=f"{said[200:600]} {counted}".strip(),
    )


def checked(
    open_x: Callable[[], XApi], store: Store, posts: Sequence[Source], most: int
) -> dict[str, Source | None]:
    """What X says about posts that a model reported, by source ID. Nothing if X has no such post.

    Posts we already have cost nothing. Of the others only the first few are looked up, because
    each is charged. A post that isn't in the answer wasn't checked.
    """
    saved = (load(store, SAVED, Saved) or Saved()).posts
    numbers = {post.url.rsplit("/", 1)[-1]: post.id for post in posts}
    known = {numbers[name]: as_source(saved[name].post) for name in numbers if name in saved}
    unknown = [name for name in numbers if name not in saved][:most]
    try:
        found = {post.id: as_source(post) for post in open_x().look_up(unknown)}
    except OwnerError:
        return {**known}
    return {**known, **{numbers[name]: found.get(name) for name in unknown}}
