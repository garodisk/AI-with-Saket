"""The program's record of every draft: its versions, its claims and whether they still hold."""

from datetime import datetime
from enum import StrEnum

from pydantic import Field

from saket_os.errors import OwnerError
from saket_os.evidence import Claim, Passage, Record
from saket_os.research.answers import Audience, Language
from saket_os.store import Store, checksum, load, save

FOLDER = "drafts"


class Kind(StrEnum):
    SUBSTACK = "substack"
    LINKEDIN_NEWSLETTER = "linkedin_newsletter"
    LINKEDIN_POST = "linkedin_post"
    X_POST = "x_post"
    VIDEO_SCRIPT = "video_script"


class State(StrEnum):
    READY = "ready"
    EDITED = "edited"  # the owner changed the file
    OUTDATED = "outdated"  # a claim it used was corrected or withdrawn


class Version(Record):
    number: int
    file: str
    checksum: str
    made: datetime
    passages: list[Passage]
    claims: dict[str, str]  # each claim it used, and what the claim said then


class Draft(Record):
    id: str
    kind: Kind
    title: str
    audience: Audience
    language: Language
    versions: list[Version]

    @property
    def latest(self) -> Version:
        return self.versions[-1]


class Book(Record):
    batch: str
    edition: str | None = None  # where its claims come from, if not from the batch itself
    drafts: list[Draft] = Field(default_factory=list)

    def find(self, name: str) -> Draft:
        for draft in self.drafts:
            if draft.id == name:
                return draft
        raise OwnerError(f"There is no draft with that name in {self.batch}")


def book_path(batch: str) -> str:
    return f"{FOLDER}/{batch}/drafts.json"


def load_book(store: Store, batch: str) -> Book:
    return load(store, book_path(batch), Book) or Book(batch=batch)


def save_book(store: Store, book: Book) -> None:
    save(store, book_path(book.batch), book)


def fingerprint(claim: Claim) -> str:
    return checksum(claim.text.encode())[:16]


def read_text(store: Store, book: Book, draft: Draft) -> str:
    """What the file says now, which may be the owner's own words."""
    content = store.read(f"{FOLDER}/{book.batch}/{draft.latest.file}")
    if content is None:
        raise OwnerError(f"The file of draft {draft.id} is gone")
    return content.decode()


def state_of(store: Store, book: Book, draft: Draft, claims: dict[str, Claim]) -> State:
    current = {name: fingerprint(claim) for name, claim in claims.items()}
    if any(current.get(name) != seen for name, seen in draft.latest.claims.items()):
        return State.OUTDATED
    same = checksum(read_text(store, book, draft).encode()) == draft.latest.checksum
    return State.READY if same else State.EDITED
