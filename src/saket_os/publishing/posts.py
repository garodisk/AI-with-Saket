"""The queue of posts, and what exactly the owner approves."""

import fcntl
from collections.abc import Generator, Sequence
from contextlib import contextmanager
from datetime import datetime
from enum import StrEnum

from pydantic import Field

from saket_os.drafts.writing import NOT_REPORTED, PLACEHOLDER, x_length
from saket_os.errors import OwnerError
from saket_os.evidence import REMOVED, Record
from saket_os.publishing.settings import ChannelSettings, Send, Service, Visibility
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
NEEDS_VIDEO = {Service.INSTAGRAM, Service.YOUTUBE}
TITLE_CHARACTERS = 100


class Origin(Record):
    """The draft or video a post was made from, as it was then."""

    batch: str = ""  # empty for a video
    name: str
    version: int
    checksum: str  # of the draft's file or the video


class Public(Record):
    """Everything that strangers will see, and where. This is what gets approved."""

    channel: str
    service: Service
    account: str  # its name in Buffer
    destination: str  # its ID there, so that another account can't take its place
    send: Send
    visibility: Visibility
    title: str
    text: str
    file_checksum: str = ""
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


class State(StrEnum):
    PREPARED = "prepared"  # approved or not: see `approved`
    SENDING = "sending"
    UNCERTAIN = "uncertain"  # it may be in Buffer
    REFUSED = "refused"
    IN_BUFFER = "in_buffer"
    PUBLISHED = "published"
    REMOVED = "removed"  # deleted in Buffer before it was published


WENT_OUT = {State.SENDING, State.UNCERTAIN, State.IN_BUFFER, State.PUBLISHED}


class Post(Record):
    id: str
    public: Public
    origin: Origin
    about: About
    made: datetime
    file: str = ""  # where the video is on this Mac
    state: State = State.PREPARED
    approved_code: str = ""
    approved_at: datetime | None = None
    asset: str = ""  # Buffer's copy of the video
    attempted: datetime | None = None
    buffer_id: str = ""
    problem: str = ""  # private: it can hold a service's own words
    url: str = ""
    published: datetime | None = None

    @property
    def code(self) -> str:
        """Stands for exactly this content, from exactly this draft or video."""
        content = f"{self.public.model_dump_json()}\n{self.origin.model_dump_json()}"
        return checksum(content.encode())[:8]

    @property
    def approved(self) -> bool:
        return self.approved_code == self.code


class Queue(Record):
    posts: list[Post] = Field(default_factory=list)

    def find(self, name: str) -> Post:
        for post in self.posts:
            if post.id == name:
                return post
        raise OwnerError("There is no post with that name. `saket publish list` shows them")


class Paused(Record):
    since: datetime | None


def load_queue(store: Store) -> Queue:
    return load(store, QUEUE, Queue) or Queue()


def save_queue(store: Store, queue: Queue) -> None:
    save(store, QUEUE, queue)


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


def with_channel(public: Public, settings: ChannelSettings) -> Public:
    """The same content under the channel's settings as they are now."""
    return public.model_copy(
        update={
            "service": settings.service,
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
    if public.service in NEEDS_VIDEO and not public.file_checksum:
        found.append(f"{public.service.value} needs a video")
    if public.service is Service.YOUTUBE and not 0 < len(public.title) <= TITLE_CHARACTERS:
        found.append(f"YouTube needs a title of at most {TITLE_CHARACTERS} characters")
    return found


def refuse(found: Sequence[str]) -> None:
    if found:
        raise OwnerError(". ".join(found))
