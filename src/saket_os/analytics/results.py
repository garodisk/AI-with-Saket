"""The numbers of each post at the same ages. Every file here has one writer: see the spec."""

from collections.abc import Mapping
from datetime import datetime, timedelta

from pydantic import Field

from saket_os.analytics.settings import Age, AnalyticsSettings, Where
from saket_os.errors import MissingError, OwnerError
from saket_os.evidence import Record
from saket_os.publishing.buffer import Result
from saket_os.publishing.posts import About, Post, State, load_queue
from saket_os.publishing.settings import Route, Send, Service
from saket_os.safe_log import Event, log, log_error
from saket_os.store import Store, load, save
from saket_os.workspace import Workspace

FROM_BUFFER = "analytics/results.json"  # written by the daily run
BY_HAND = "analytics/by_hand.json"  # written on the owner's Mac
TITLE = 80
PICTURES = {"carousel", "picture"}


class Snapshot(Record):
    at: datetime  # when these numbers were true
    read: datetime  # when we read them
    numbers: dict[str, float]
    unclear: list[str] = Field(default_factory=list)  # 0, or not reported. Nobody knows which


class Track(Record):
    """One published post."""

    id: str
    where: Where
    title: str
    url: str
    published: datetime
    about: About | None = None  # None for a post made outside this program
    seen: dict[Age, Snapshot] = Field(default_factory=dict)

    def hours(self, moment: datetime) -> float:
        return (moment - self.published) / timedelta(hours=1)

    def note(
        self, snapshot: Snapshot, settings: AnalyticsSettings, corrects: bool = False
    ) -> Age | None:
        """Keeps the numbers if they are the closest yet to an age, or correct what is there.

        Numbers with the one that posts are compared by win over numbers without it.
        """
        hours, main = self.hours(snapshot.at), settings.main_number[self.where]

        def worse(seen: Snapshot, target: float) -> tuple[bool, float]:
            return main not in seen.numbers, abs(self.hours(seen.at) - target)

        for age, window in settings.ages.items():
            if window.from_hours <= hours <= window.to_hours:
                known = self.seen.get(age)
                target = window.target_hours
                if corrects or not known or worse(snapshot, target) <= worse(known, target):
                    self.seen[age] = snapshot
                return age
        return None


class Results(Record):
    collected: datetime | None = None
    tracks: list[Track] = Field(default_factory=list)


def place_of(service: str, about: About | None) -> Where | None:
    if service == Service.X:
        return Where.X
    if service == Service.LINKEDIN and about and about.format == "newsletter":
        return Where.LINKEDIN_NEWSLETTER
    if service == Service.INSTAGRAM and about and about.format in PICTURES:
        return Where.INSTAGRAM_POST
    return Where(service) if service in list(Where) else None


def load_results(store: Store, path: str) -> Results:
    return load(store, path, Results) or Results()


def _first_line(text: str) -> str:
    line = text.strip().split("\n")[0]
    return line if len(line) <= TITLE else line[: TITLE - 1] + "…"


def collect(workspace: Workspace, settings: AnalyticsSettings) -> Results:
    """Reads what Buffer, and YouTube for its direct uploads, know about recent posts."""
    now, publisher = workspace.now(), workspace.publisher()
    results = load_results(workspace.store, FROM_BUFFER)
    known = {track.id: track for track in results.tracks}
    ours = {p.buffer_id: p for p in load_queue(workspace.store).posts if p.buffer_id}
    services = {channel.id: channel.service for channel in publisher.channels()}
    since = now - timedelta(days=settings.follow_days)
    for found in [*publisher.results(since), *_straight(workspace, ours, services, since)]:
        about = ours[found.id].about if found.id in ours else None
        where = place_of(services.get(found.channel, ""), about)
        if where is None:
            continue
        track = known.get(found.id)
        if track is None:
            track = Track(
                id=found.id,
                where=where,
                title=_first_line(found.text),
                url=found.url,
                published=found.published,
            )
            known[found.id] = track
            results.tracks.append(track)
        track.about, track.url = about or track.about, found.url or track.url
        if found.numbers:
            seen = Snapshot(
                at=found.updated or now,
                read=now,
                numbers=dict(found.numbers),
                unclear=sorted(found.unclear),
            )
            track.note(seen, settings)
    results.collected = now
    save(workspace.store, FROM_BUFFER, results)
    return results


def _straight(
    workspace: Workspace, ours: Mapping[str, Post], services: dict[str, str], since: datetime
) -> list[Result]:
    """Of the videos that we uploaded to YouTube ourselves. Buffer doesn't know those."""
    uploads = [name for name, post in ours.items() if post.public.through is Route.YOUTUBE]
    if not uploads:
        return []
    try:
        uploader = workspace.uploader()
    except MissingError as error:  # what Buffer knows is still worth keeping
        log(Event.ANALYTICS, youtube_uploads_left_out=len(uploads))
        log_error(error)
        return []
    services |= {ours[name].public.destination: Service.YOUTUBE for name in uploads}
    return [r for r in uploader.results(uploads) if r.published >= since]


def _track_of(post: Post) -> Track | None:
    where = place_of(post.public.service, post.about)
    if post.public.send is not Send.BY_HAND or post.state is not State.PUBLISHED:
        return None
    if where is None or post.published is None:
        return None
    return Track(
        id=post.id,
        where=where,
        title=_first_line(post.public.title or post.public.text),
        url=post.url,
        published=post.published,
        about=post.about,
    )


def add_by_hand(
    workspace: Workspace, settings: AnalyticsSettings, name: str, numbers: Mapping[str, float]
) -> tuple[Track, Age]:
    """Numbers the owner reads on a site now."""
    new = _track_of(load_queue(workspace.store).find(name))
    if new is None:
        raise OwnerError("Only for posts made by hand, after `saket publish done`")
    if settings.main_number[new.where] not in numbers:
        raise OwnerError(f"Posts there are compared by {settings.main_number[new.where]}. Add it")
    results = load_results(workspace.store, BY_HAND)
    track = next((track for track in results.tracks if track.id == name), new)
    track.published, track.about = new.published, new.about
    earlier, track.seen = track.seen, {}
    for snapshot in earlier.values():
        track.note(snapshot, settings)  # the date may have been corrected since
    now = workspace.now()
    age = track.note(Snapshot(at=now, read=now, numbers=dict(numbers)), settings, corrects=True)
    if age is None:
        raise OwnerError(
            f"The post is {track.hours(now):.0f} hours old. Numbers count at about "
            "24 hours and about seven days"
        )
    if track is new:
        results.tracks.append(track)
    save(workspace.store, BY_HAND, results)
    return track, age


def every_track(store: Store) -> list[Track]:
    """The posts of Buffer and YouTube, and those made by hand, with numbers or without."""
    entered = load_results(store, BY_HAND).tracks
    known = {track.id for track in entered}
    waiting = [_track_of(post) for post in load_queue(store).posts if post.id not in known]
    tracks = [*load_results(store, FROM_BUFFER).tracks, *entered, *filter(None, waiting)]
    return sorted(tracks, key=lambda track: track.published)
