"""An editable video: the originals, the words and every version of the edit."""

from datetime import datetime
from enum import StrEnum
from itertools import pairwise
from pathlib import Path

from pydantic import Field, model_validator

from saket_os.errors import OwnerError
from saket_os.evidence import Record
from saket_os.inbox.folder import file_checksum
from saket_os.speech import Word
from saket_os.store import LocalStore, load, save
from saket_os.usage import Line
from saket_os.visuals.plan import Picture

FOLDER = "video"


class Basis(Record):
    """The draft or visual that a file was made from, and what its claims said then."""

    batch: str
    piece: str
    claims: dict[str, str]


class Media(Record):
    """An original. The program reads it and never changes it."""

    name: str
    path: str
    checksum: str
    seconds: float  # 0 for a still picture
    width: int
    height: int
    sound: bool = False
    hdr: bool = False
    made_with_ai: bool = False
    rights: Picture | None = None  # who made it and why it may be used. None is the owner's own
    inbox: str = ""  # its name in the inbox, which keeps the file
    kept: str = ""  # where a copy is in Drive, for anything that isn't in the inbox
    basis: Basis | None = None


class CutReason(StrEnum):
    TAKE = "another take is used"
    FILLER = "filler"
    REPEAT = "repeat"
    ASIDE = "aside"
    LENGTH = "to make it shorter"
    ASKED = "asked"


class Span(Record):
    """A run of words, by number from 1. Both ends are included."""

    first: int
    last: int

    @model_validator(mode="after")
    def in_order(self) -> "Span":
        if not 1 <= self.first <= self.last:
            raise ValueError("the first word must come before the last")
        return self

    @property
    def numbers(self) -> range:
        return range(self.first, self.last + 1)


class Cut(Span):
    reason: CutReason


class Template(StrEnum):
    POINTS = "points"  # a title and up to four lines, one after another
    COMPARE = "compare"  # a title and two things side by side
    NUMBER = "number"  # one large figure and what it means
    FLOW = "flow"  # steps with arrows between them


LINES = {
    Template.POINTS: (1, 4),
    Template.COMPARE: (2, 2),
    Template.NUMBER: (1, 1),
    Template.FLOW: (2, 4),
}


class Card(Record):
    template: Template
    title: str
    lines: list[str]

    @model_validator(mode="after")
    def right_number_of_lines(self) -> "Card":
        least, most = LINES[self.template]
        if not least <= len(self.lines) <= most:
            raise ValueError(f"a {self.template} card needs {least} to {most} lines")
        return self


class Place(StrEnum):
    FULL = "full"
    UPPER = "upper"


class Insert(Span):
    """Something shown while these words are spoken."""

    id: str
    place: Place
    media: str | None = None
    media_from: float = 0  # where in a clip to start, in seconds
    card: Card | None = None

    @model_validator(mode="after")
    def one_thing(self) -> "Insert":
        if (self.media is None) == (self.card is None):
            raise ValueError("an insert shows either a file or a card")
        return self


class Zoom(Span):
    """The picture comes closer while these words are spoken."""

    scale: float = Field(gt=1, le=1.5)


class Transition(StrEnum):
    FADE = "fade"  # through black
    FLASH = "flash"  # through white


class Rendered(Record):
    seconds: float
    checksums: dict[str, str]  # of each file, so that publishing can tell if one changed
    master_recipe: str  # the same recipe gives the same master, so it needn't be made again


class Version(Record):
    number: int
    made: datetime
    based_on: int | None = None
    request: str = ""
    changes: list[str] = Field(default_factory=list)
    cuts: list[Cut] = Field(default_factory=list)
    spelling: dict[int, str] = Field(default_factory=dict)  # by word number
    captions: bool = True
    caption_scale: float = Field(default=1, ge=0.5, le=1.6)
    caption_center: float | None = Field(default=None, ge=0.15, le=0.85)  # None: the setting's
    inserts: list[Insert] = Field(default_factory=list)
    zooms: list[Zoom] = Field(default_factory=list)
    transitions: dict[int, Transition] = Field(default_factory=dict)  # by the word that follows
    cover_title: str = ""
    cover_word: int = 1
    rendered: Rendered | None = None
    used: list[Line] = Field(default_factory=list)  # the services that this version needed
    delivered: datetime | None = None  # when it was copied to Drive. It never changes after that

    @property
    def cut_words(self) -> set[int]:
        return {number for cut in self.cuts for number in cut.numbers}


class Project(Record):
    name: str
    source: str  # the name of the main recording
    language: str
    media: list[Media]
    recordings: list[Media] = Field(default_factory=list)  # what the main one was put together from
    words: list[Word]
    captions: list[str]  # each word as it is written in captions
    versions: list[Version] = Field(default_factory=list)

    @model_validator(mode="after")
    def fits_together(self) -> "Project":
        if len(self.captions) != len(self.words):
            raise ValueError("there must be one caption for each word")
        lengths = {item.name: item.seconds for item in self.media}
        if len({version.number for version in self.versions}) < len(self.versions):
            raise ValueError("two versions have the same number")
        for version in self.versions:
            for span in [*version.cuts, *version.inserts, *version.zooms]:
                if self.words and span.last > len(self.words):
                    raise ValueError(f"version {version.number} names a word that doesn't exist")
            for one, two in pairwise(sorted(version.inserts, key=lambda insert: insert.first)):
                if two.first <= one.last:
                    raise ValueError(f"version {version.number} shows two pictures at once")
            for insert in version.inserts:
                if insert.media and insert.media not in lengths:
                    raise ValueError(f"version {version.number} shows a file that wasn't added")
                length = lengths.get(insert.media or "", 0)
                if length and insert.media_from >= length:
                    raise ValueError(f"version {version.number} starts a clip after its end")
        return self

    @property
    def latest(self) -> Version:
        return self.versions[-1]

    def version(self, number: int | None) -> Version:
        if number is None:
            return self.latest
        for version in self.versions:
            if version.number == number:
                return version
        raise OwnerError(f"There is no version {number}")

    def original(self, name: str) -> Media:
        for item in self.media:
            if item.name == name:
                return item
        raise OwnerError("There is no file with that name in the project. Add it first")

    def bases(self, version: Version) -> list[Basis]:
        """What the facts in this version rest on, as far as the program made them."""
        shown = {self.source, *(insert.media for insert in version.inserts)}
        return [item.basis for item in self.media if item.name in shown and item.basis]

    def caption(self, number: int, version: Version) -> str:
        return version.spelling.get(number) or self.captions[number - 1]


def checked_path(media: Media) -> Path:
    """The original's place, if it is still the very same file."""
    path = Path(media.path)
    if not path.is_file():
        raise OwnerError(
            f"{media.name} isn't where it was. Put it back, or add it again from its new place"
        )
    if file_checksum(path) != media.checksum:
        raise OwnerError(f"{media.name} has changed since it was added. Add it under a new name")
    return path


def project_path(name: str) -> str:
    return f"{FOLDER}/{name}/project.json"


def load_project(store: LocalStore, name: str) -> Project:
    try:
        found = load(store, project_path(name), Project)
    except ValueError:
        raise OwnerError(
            f"{project_path(name)} doesn't fit together. Undo the last edit by hand"
        ) from None
    if found is None:
        raise OwnerError("There is no video project with that name")
    return found


def save_project(store: LocalStore, project: Project) -> None:
    save(store, project_path(project.name), Project.model_validate(project.model_dump()))
