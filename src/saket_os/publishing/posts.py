"""The queue of posts, and what exactly the owner approves."""

import fcntl
from collections.abc import Generator, Sequence
from contextlib import contextmanager
from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import Field, PrivateAttr, model_validator

from saket_os.drafts.writing import NOT_REPORTED, PLACEHOLDER, x_length
from saket_os.errors import OwnerError
from saket_os.evidence import REMOVED, Record
from saket_os.publishing.settings import ChannelSettings, Route, Send, Service, Visibility
from saket_os.store import LocalStore, Store, checksum, load, save

QUEUE = "publishing/queue.json"
PAUSED = "publishing/paused.json"

LONGEST = {
    Service.INSTAGRAM: 2200,
    Service.YOUTUBE: 5000,
    Service.X: 280,
    Service.LINKEDIN: 3000,
    Service.SUBSTACK: 200_000,
}
LONGEST_ARTICLE = 100_000
MOST_PICTURES = {Service.INSTAGRAM: 20, Service.X: 4, Service.LINKEDIN: 20}
TITLE_CHARACTERS = 100


class Origin(Record):
    """The draft or video a post was made from, as it was then."""

    batch: str = ""  # empty for a video
    name: str
    version: int
    checksum: str  # of the draft's file, the video or the visual's files
    visual: str = ""  # the visual whose pictures it shows, if any
    visual_version: int = 0


class Picture(Record):
    checksum: str
    alt_text: str


class Public(Record):
    """Everything that strangers will see, and where. This is what gets approved."""

    channel: str
    service: Service
    account: str  # its name there
    destination: str  # its ID there, so that another account can't take its place
    through: Route = Route.BUFFER
    send: Send
    visibility: Visibility
    title: str
    text: str
    file_checksum: str = ""  # of the video or the document
    document_title: str = ""  # only a document has one
    pictures: list[Picture] = Field(default_factory=list)  # in the order they are shown
    when: datetime | None = None
    made_with_ai: bool = False


class Presenter(StrEnum):
    OWNER = "owner"
    AVATAR = "avatar"
    NONE = "none"


class About(Record):
    """What the results are compared by later."""

    audience: str
    format: str
    language: str
    presenter: Presenter
    # Only posts with pictures have these.
    topic: str = ""
    opening: str = ""  # the kind of first line
    arc: str = ""
    slides: str = ""
    look: str = ""

    def labels(self) -> dict[str, str]:
        return {name: str(value) for name, value in self if value}


class State(StrEnum):
    PREPARED = "prepared"  # approved or not: see `approved`
    SENDING = "sending"
    UNCERTAIN = "uncertain"  # it may have gone through
    REFUSED = "refused"
    HANDED_OVER = "handed_over"  # Buffer or YouTube has it
    PUBLISHED = "published"
    REMOVED = "removed"  # deleted there


WENT_OUT = {State.SENDING, State.UNCERTAIN, State.HANDED_OVER, State.PUBLISHED}


class Upload(Record):
    """An upload straight to YouTube that was started. Its address is a key of its own."""

    address: str = Field(repr=False)
    size: int
    code: str  # of the content it was started for


class Post(Record):
    id: str
    public: Public
    origin: Origin
    about: About
    made: datetime
    file: str = ""  # where the video is on this Mac
    files: list[str] = Field(default_factory=list)  # pictures or a document, in private storage
    to_check: list[str] = Field(default_factory=list)  # what no source clearly supports
    state: State = State.PREPARED
    approved_code: str = ""
    approved_at: datetime | None = None
    uploaded: dict[str, str] = Field(default_factory=dict)  # Buffer's copies, by checksum
    upload: Upload | None = None
    attempted: datetime | None = None
    buffer_id: str = ""  # or YouTube's, if it went straight there
    problem: str = ""  # private: it can hold a service's own words
    url: str = ""
    published: datetime | None = None

    @model_validator(mode="before")
    @classmethod
    def without_the_old_name(cls, data: Any) -> Any:
        """Queues from before pictures had one `asset`. It would only be uploaded again."""
        if isinstance(data, dict):
            data.pop("asset", None)
        return data

    @property
    def code(self) -> str:
        """Stands for exactly this content, from exactly this draft or video."""
        content = f"{self.public.model_dump_json()}\n{self.origin.model_dump_json()}"
        return checksum(content.encode())[:8]

    @property
    def approved(self) -> bool:
        return self.approved_code == self.code


# How far a post has got. What another run found out about it is never replaced by less.
STEPS = {
    State.PREPARED: 0,
    State.REFUSED: 0,
    State.SENDING: 1,
    State.UNCERTAIN: 1,
    State.HANDED_OVER: 2,
    State.PUBLISHED: 3,
    State.REMOVED: 3,
}


class Queue(Record):
    posts: list[Post] = Field(default_factory=list)
    _seen: dict[str, str] = PrivateAttr(default_factory=dict)  # each post as it was read or saved

    def find(self, name: str) -> Post:
        for post in self.posts:
            if post.id == name:
                return post
        raise OwnerError("There is no post with that name. `saket publish list` shows them")


class Paused(Record):
    since: datetime | None


def load_queue(store: Store) -> Queue:
    return _as_seen(load(store, QUEUE, Queue) or Queue())


def _as_seen(queue: Queue) -> Queue:
    queue._seen = {post.id: post.model_dump_json() for post in queue.posts}
    return queue


def save_queue(store: Store, queue: Queue) -> None:
    """Puts in only what changed here, because on GitHub another run may have saved since.

    Drive has no locks. Without this, a list that was read before a post went out would bring its
    approval back, and the post would go out again.
    """
    saved = {post.id: post for post in load_queue(store).posts}
    kept = []
    for post in queue.posts:
        other, before = saved.pop(post.id, None), queue._seen.get(post.id)
        changed_here = post.model_dump_json() != before
        if other is None:
            # Dropped by another run, unless it is new here or has gone out.
            if before is None or (changed_here and STEPS[post.state]):
                kept.append(post)
            continue
        changed_there = other.model_dump_json() != before
        if changed_there and (not changed_here or STEPS[other.state] > STEPS[post.state]):
            for name in Post.model_fields:  # in place, for whoever is working through the list
                setattr(post, name, getattr(other, name))
        elif changed_there and other.approved_code != post.approved_code:
            post.approved_code, post.approved_at = "", None  # both changed it, so ask again
        kept.append(post)
    # What is left was made by another run, or was dropped here. One that went out stays.
    kept += [p for p in saved.values() if p.id not in queue._seen or STEPS[p.state]]
    queue.posts = kept
    save(store, QUEUE, queue)
    _as_seen(queue)


@contextmanager
def alone(local: LocalStore) -> Generator[None]:
    """Only one command at a time may change the queue. This covers one Mac, not two."""
    folder = local.root / "publishing"
    folder.mkdir(parents=True, exist_ok=True)
    with (folder / "one-at-a-time").open("w") as file:
        try:
            fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise OwnerError(
                "Another publish command is still running. Try again when it has finished"
            ) from None
        yield


def is_paused(store: Store) -> bool:
    found = load(store, PAUSED, Paused)
    return found is not None and found.since is not None


def approved_files(public: Public) -> list[str]:
    """The checksums of the pictures or the document, in order."""
    return [p.checksum for p in public.pictures] or list(filter(None, [public.file_checksum]))


def with_channel(public: Public, settings: ChannelSettings) -> Public:
    """The same content under the channel's settings as they are now."""
    return public.model_copy(
        update={
            "service": settings.service,
            "through": settings.through,
            "send": settings.send,
            "visibility": settings.visibility,
        }
    )


def problems(public: Public) -> list[str]:
    """Why this can't be published as it is. Never quotes the text."""
    found = []
    texts = (public.title, public.text)
    if any(PLACEHOLDER.search(t) or REMOVED in t or NOT_REPORTED in t for t in texts):
        found.append("It still has a place to fill in, such as [Your take: …]")
    if not public.text.strip():
        found.append("It has no text")
    length = x_length(public.text) if public.service is Service.X else len(public.text)
    longest = LONGEST[public.service]
    if public.service is Service.LINKEDIN and public.send is Send.BY_HAND:
        longest = LONGEST_ARTICLE  # only a person can publish an article or a newsletter there
    if length > longest:
        found.append(f"It has {length} characters. The limit there is {longest}")
    has_video = bool(public.file_checksum) and not public.document_title
    if public.service is Service.YOUTUBE and not has_video:
        found.append("youtube needs a video")
    if public.service is Service.INSTAGRAM and not (has_video or public.pictures):
        found.append("instagram needs a video or pictures")
    if public.pictures:
        found += _wrong_pictures(public)
    if public.service is Service.YOUTUBE and not 0 < len(public.title) <= TITLE_CHARACTERS:
        found.append(f"YouTube needs a title of at most {TITLE_CHARACTERS} characters")
    if public.service is Service.YOUTUBE and any(set("<>") & set(text) for text in texts):
        found.append("YouTube takes no < or >")
    becomes_public = public.send is Send.SCHEDULE and public.visibility is Visibility.PUBLIC
    if public.through is Route.YOUTUBE and public.when and not becomes_public:
        found.append("Straight to YouTube, only a scheduled public video can have a time")
    return found


def _wrong_pictures(public: Public) -> list[str]:
    found, most = [], MOST_PICTURES.get(public.service, 0)
    if len(public.pictures) > most:
        found.append(f"It has {len(public.pictures)} pictures. The limit there is {most}")
    if any(not picture.alt_text for picture in public.pictures):
        found.append("A picture has no alt text")
    return found


def refuse(found: Sequence[str]) -> None:
    if found:
        raise OwnerError(". ".join(found))
