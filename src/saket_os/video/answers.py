"""The shapes a model must answer in. It names words by number, and code does the rest."""

from enum import StrEnum

from saket_os.evidence import Record
from saket_os.video.project import Place, Template


class Aside(Record):
    first: int
    last: int


class Asides(Record):
    asides: list[Aside]


class Take(Record):
    """Something that was said again. The kept one stays and the other goes."""

    first: int
    last: int
    kept_first: int
    kept_last: int
    why: str


class Takes(Record):
    takes: list[Take]


class Moment(Record):
    first: int
    last: int


class Shorter(Record):
    cuts: list[Moment]


class CardIdea(Record):
    first: int
    last: int
    template: Template
    title: str
    lines: list[str]


class Visuals(Record):
    cards: list[CardIdea]
    zooms: list[Moment]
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
    CAPTION_SIZE = "caption_size"
    CAPTION_PLACE = "caption_place"
    ZOOM = "zoom"
    ZOOM_OFF = "zoom_off"
    TRANSITION = "transition"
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
    amount: float  # a percentage


class Changes(Record):
    changes: list[Change]
    cannot_do: str
