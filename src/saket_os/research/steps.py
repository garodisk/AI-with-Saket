"""The writing steps. A model proposes, and code checks every answer before it is used."""

import re
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, time, timedelta

from pydantic import Field

from saket_os.asking import ask, instructions
from saket_os.errors import OwnerError
from saket_os.evidence import (
    Access,
    Claim,
    Confidence,
    Record,
    Source,
    SourceKind,
    as_material,
    claim_id,
    is_quoted,
    source_id,
    unsupported_numbers,
    without_links,
)
from saket_os.providers import Provider, Request, XSearch
from saket_os.research.answers import (
    ClaimList,
    Discussed,
    Discussions,
    FoundPages,
    FoundPost,
    FoundPosts,
    Selection,
    VideoNotes,
)
from saket_os.research.collect import Candidate, Gap, GapReason
from saket_os.research.settings import ResearchSettings
from saket_os.safe_log import log_error
from saket_os.web import Link, PageError, Web, canonical_url, links_in, readable_text

POST = re.compile(r"^https://x\.com/([A-Za-z0-9_]{1,15})/status/(\d+)$")
SHORTEST_ARTICLE = 200  # fewer characters than this is a cookie notice or an error page


class Read(Record):
    """What was read in depth, and what couldn't be."""

    sources: list[Source]
    events: list[list[str]]  # the source IDs of each event, in the order they were chosen
    gaps: list[Gap]
    links: dict[str, list[Link]] = Field(default_factory=dict)  # by the source that has them


class Posts(Record):
    posts: dict[int, list[Source]]  # by the event's place in the list, from 0
    gaps: list[Gap]


class Claims(Record):
    claims: list[Claim]
    dropped: int  # claims a model gave that its source doesn't support


def search_web(
    provider: Provider,
    known: Sequence[Candidate],
    since: datetime,
    until: datetime,
    limit: int,
    leads: Sequence[str] = (),
) -> list[Candidate]:
    """`leads` say what to look for. They are never evidence, and only real pages come back."""
    answer = ask(
        provider,
        Request(
            instructions=instructions(
                "search_web", since=since.date(), until=until.date(), limit=limit
            ),
            evidence=as_material(known_headlines=[item.title for item in known], leads=list(leads)),
            output=FoundPages,
            web_search=True,
        ),
    )
    found = []
    seen = {item.id for item in known}
    for page in answer.data.pages[:limit]:
        published = _day(page.published)
        # A page only has a day, so it counts if any part of that day is in the period.
        if published is None or not since - timedelta(days=1) < published <= until:
            continue
        address = canonical_url(page.url)
        if not page.url.startswith("https://") or not address or source_id(address) in seen:
            continue
        seen.add(source_id(address))
        found.append(
            Candidate(
                id=source_id(address),
                url=address,
                title=page.title[:300],
                publisher=page.publisher[:100],
                author="",
                published=published,
                observed=until,
                kind=SourceKind.WEB,
                snippet="",
            )
        )
    return found


def _day(text: str) -> datetime | None:
    try:
        return datetime.combine(datetime.fromisoformat(text).date(), time(), UTC)
    except ValueError:
        return None


def select(
    provider: Provider,
    shown: Sequence[Candidate],
    about: Mapping[str, Mapping[str, str]],
    settings: ResearchSettings,
) -> Selection:
    limits = settings.limits
    known = {item.id for item in shown}

    def problems(answer: Selection) -> list[str]:
        used = [name for event in answer.events for name in event.headline_ids]
        unknown = sorted(set(used) - known)
        return [f"These IDs aren't in the material: {unknown}"] if unknown else []

    answer = ask(
        provider,
        Request(
            instructions=instructions(
                "select",
                events=limits.events,
                sources=limits.sources_per_event,
                videos=settings.videos.watched,
            ),
            evidence=as_material(
                headlines=[
                    item.model_dump(
                        mode="json",
                        include={"id", "title", "publisher", "kind", "published", "snippet"},
                    )
                    | about.get(item.id, {})
                    for item in shown
                ]
            ),
            output=Selection,
        ),
        problems,
    )
    taken: set[str] = set()
    events = []
    for event in answer.data.events[: limits.events]:
        ids = [name for name in dict.fromkeys(event.headline_ids) if name in known - taken]
        ids = ids[: limits.sources_per_event]
        taken.update(ids)
        if ids:
            events.append(event.model_copy(update={"headline_ids": ids}))
    return Selection(events=events)


@dataclass
class Reader:
    """Opens the chosen sources: pages with code, videos with a model."""

    web: Web
    settings: ResearchSettings
    video: Provider | None
    now: datetime
    ready: Mapping[str, Source] = field(default_factory=dict)  # posts, whose text we have
    minutes: Mapping[str, float] = field(default_factory=dict)  # of videos, where known
    gaps: list[Gap] = field(default_factory=list)
    links: dict[str, list[Link]] = field(default_factory=dict)
    videos_watched: int = 0
    minutes_watched: float = 0

    def read(self, item: Candidate) -> Source:
        if item.id in self.ready:
            return self.ready[item.id]
        text, access = "", Access.FEED_SUMMARY
        if item.kind is SourceKind.VIDEO:
            text, access = self._watch(item)
        else:
            try:
                limit = self.settings.limits.characters_per_source
                page = self.web.get(item.url)
                text, access = readable_text(page, limit), Access.FULL_TEXT
                self.links[item.id] = links_in(page)
            except PageError:
                text = ""
        if len(text) < SHORTEST_ARTICLE and access is Access.FULL_TEXT:
            text, access = "", Access.FEED_SUMMARY
        if access is Access.FEED_SUMMARY:
            text = f"{item.title}. {item.snippet}"
        return Source(
            id=item.id,
            url=item.url,
            title=item.title,
            publisher=item.publisher,
            author=item.author,
            published=item.published,
            observed=self.now,
            kind=item.kind,
            access=access,
            text=text,
        )

    def _watch(self, item: Candidate) -> tuple[str, Access]:
        limits, length = self.settings.videos, self.minutes.get(item.id)
        to_watch = min(length or limits.minutes_each, limits.minutes_each)
        if (
            self.video is None
            or self.videos_watched >= limits.watched
            or self.minutes_watched + to_watch > limits.minutes_total
        ):
            return "", Access.FEED_SUMMARY
        self.videos_watched += 1
        self.minutes_watched += to_watch
        fits = length is not None and length <= limits.minutes_each
        cut = None if fits else limits.minutes_each
        try:
            answer = ask(
                self.video,
                Request(
                    instructions("watch_video"),
                    VideoNotes,
                    video_url=item.url,
                    video_minutes=cut,
                    video_length=to_watch if length else None,
                ),
            )
        except OwnerError as error:
            log_error(error)
            self.gaps.append(Gap(source=item.publisher, reason=GapReason.PROVIDER_FAILED))
            return "", Access.FEED_SUMMARY
        notes = "\n".join(f"[{note.at}] {note.text}" for note in answer.data.notes)
        if cut:
            whole = f"{length:.0f}" if length else "an unknown number of"
            notes += f"\nOnly the first {cut} of {whole} minutes were watched."
        return notes, Access.MODEL_NOTES


def search_x(
    provider: Provider,
    events: Sequence[str],
    settings: ResearchSettings,
    since: datetime,
    until: datetime,
) -> dict[int, list[Source]]:
    """Posts about the chosen events, by the event's place in the list."""
    limit = settings.limits.x_posts
    answer = ask(
        provider,
        Request(
            instructions=instructions("search_x", limit=limit),
            evidence=as_material(events=dict(enumerate(events, start=1))),
            output=FoundPosts,
            x_search=_days(since, until),
        ),
    )
    found: dict[int, list[Source]] = {}
    for post in answer.data.posts[:limit]:
        source = _reported(post, answer.cited_urls, until)
        if source and 1 <= post.event <= len(events):
            found.setdefault(post.event - 1, []).append(source)
    return found


def find_discussions(
    provider: Provider, known: Sequence[Source], limit: int, since: datetime, until: datetime
) -> list[Source]:
    """Posts about what people talk about, whatever the news and our own searches found."""
    answer = ask(
        provider,
        Request(
            instructions=instructions(
                "discussions", since=since.date(), until=until.date(), limit=limit
            ),
            evidence=as_material(known_posts=[s.text[:200] for s in known if s.is_open]),
            output=Discussions,
            x_search=_days(since, until),
        ),
    )
    have = {source.id for source in known}
    found = [_reported(post, answer.cited_urls, until) for post in answer.data.posts[:limit]]
    return list({s.id: s for s in found if s and s.id not in have}.values())


def _days(since: datetime, until: datetime) -> XSearch:
    return XSearch(since.date(), until.date() + timedelta(days=1))


def _reported(
    post: FoundPost | Discussed, cited_urls: Collection[str], now: datetime
) -> Source | None:
    """A post in a model's words. Nothing if its address can't be one."""
    address = canonical_url(post.url)
    match = POST.match(address)
    if not match or not post.text.strip():
        return None
    cited = {url.rstrip("/").rsplit("/", 1)[-1] for url in cited_urls}
    return Source(
        id=source_id(address),
        url=address,
        title=f"Post by @{match[1]}",
        publisher="X",
        author=f"@{match[1]}",
        published=_day(post.published),
        observed=now,
        kind=SourceKind.X_POST,
        access=Access.CITED_POST if match[2] in cited else Access.REPORTED_POST,
        text=post.text,
    )


def extract_claims(
    provider: Provider, event: str, sources: Sequence[Source], prompt: str = "claims"
) -> Claims:
    """Keeps only claims whose quoted words are really in the source."""
    by_id = {source.id: source for source in sources}
    answer = ask(
        provider,
        Request(
            instructions=instructions(prompt),
            evidence=as_material(
                event=event,
                sources=[
                    source.model_dump(
                        mode="json",
                        include={"id", "title", "publisher", "kind", "access", "published", "text"},
                    )
                    for source in sources
                ],
            ),
            output=ClaimList,
        ),
        lambda answer: [
            f"Claim {number}: {problem}"
            for number, claim in enumerate(answer.claims, start=1)
            if (
                problem := claim_problem(
                    claim.source_id, claim.text, claim.quote, claim.caveat, by_id
                )
            )
        ],
    )
    kept: dict[str, Claim] = {}
    for claim in without_links(answer.data).claims:
        if claim_problem(claim.source_id, claim.text, claim.quote, claim.caveat, by_id):
            continue
        source = by_id[claim.source_id]
        name = claim_id(claim.source_id, claim.text)
        confidence, caveat = claim.confidence, claim.caveat
        if source.access in HOW_KNOWN:
            confidence = Confidence.LOW
            caveat = f"{HOW_KNOWN[source.access]} {caveat}".strip()
        kept[name] = Claim(
            id=name,
            text=claim.text,
            source_id=claim.source_id,
            quote=claim.quote,
            confidence=confidence,
            caveat=caveat,
            event=event,
            nature=claim.nature,
        )
    return Claims(claims=list(kept.values()), dropped=len(answer.data.claims) - len(kept))


HOW_KNOWN = {
    Access.TOOL_EXPORT: "Reported by the tool that looked there.",
    Access.PRIVATE_EXPORT: "Reported by the tool that looked at your bookmarks.",
    Access.MODEL_NOTES: "From a model's notes on the video, not a transcript.",
    Access.REPORTED_POST: "The search tool reported this post but didn't list it as a source.",
    Access.FEED_SUMMARY: "Only the headline and summary could be read.",
}


def claim_problem(
    source_id: str, text: str, quote: str, caveat: str, sources: Mapping[str, Source]
) -> str | None:
    if source_id not in sources:
        return "its source isn't in the material"
    if not is_quoted(quote, sources[source_id].text):
        return "its quoted words aren't in that source. Copy them exactly"
    if unsupported_numbers(text, [quote]):
        return "it has a number that the quoted words don't"
    if unsupported_numbers(caveat, [sources[source_id].text]):
        return "its caveat has a number that the source doesn't"
    return None
