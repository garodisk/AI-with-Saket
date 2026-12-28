"""The shapes a model must answer in. It names words by number, and code does the rest."""

from enum import StrEnum

from saket_os.evidence import Record
from saket_os.video.project import Place, Template


class Aside(Record):
    first: int
    last: int


class Asides(Record):
    asides: list[Aside]


class CardIdea(Record):
    first: int
    last: int
    template: Template
    title: str
    lines: list[str]


class Visuals(Record):
    cards: list[CardIdea]
    cover_title: str


class LatinWord(Record):
    number: int
    text: str


class LatinWords(Record):
    words: list[LatinWord]


class Action(StrEnum):
    CUT = "cut"
    RESTORE = "restore"
    SPELL = "spell"
    SHOW_FILE = "show_file"
    SHOW_CARD = "show_card"
    REMOVE_PICTURE = "remove_picture"
    CAPTIONS_ON = "captions_on"
    CAPTIONS_OFF = "captions_off"
    COVER_TITLE = "cover_title"


class Change(Record):
    """One exact change. Fields that an action doesn't use are 0 or empty."""

    action: Action
    first: int
    last: int
    text: str
    file: str
    from_second: float
    picture: str
    place: Place
    template: Template
    lines: list[str]


class Changes(Record):
    changes: list[Change]
    cannot_do: str
