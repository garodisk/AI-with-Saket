"""What a visual says, page by page. This is the file the owner can edit. Code does the drawing."""

from enum import StrEnum

from pydantic import Field

from saket_os.evidence import Record


class Size(StrEnum):
    PORTRAIT = "portrait"
    SQUARE = "square"
    WIDE = "wide"


class Kind(StrEnum):
    CAROUSEL = "carousel"
    INFOGRAPHIC = "infographic"
    DIAGRAM = "diagram"
    CHART = "chart"
    COMPARISON = "comparison"
    COVER = "cover"


class Layout(StrEnum):
    COVER = "cover"
    POINTS = "points"
    STEPS = "steps"
    COMPARE = "compare"
    CHART = "chart"
    DIAGRAM = "diagram"
    STATEMENT = "statement"
    CLOSING = "closing"


class Item(Record):
    """A point, a step, a row of a table, a bar or a box, as the layout says."""

    name: str
    text: str
    cells: list[str]  # of a table's row
    value: float  # of a bar
    row: int  # of a box, from 1 at the top
    important: bool  # the one to look at


class Arrow(Record):
    from_name: str
    to_name: str
    label: str


class Page(Record):
    layout: Layout
    heading: str
    body: str
    columns: list[str]  # of a table
    items: list[Item]
    arrows: list[Arrow]
    claim_ids: list[str]
    alt_text: str


class Plan(Record):
    """What a model answers."""

    title: str
    pages: list[Page]


class Origin(StrEnum):
    OWN = "own"  # the owner's photo or screenshot
    LICENSED = "licensed"
    AI = "ai"


class Picture(Record):
    """A photo or an illustration, and why it may be used."""

    file: str  # inside the version's folder
    origin: Origin
    credit: str = ""  # shown on the page, if not empty
    source_url: str = ""
    licence: str = ""
    made_with: str = ""  # the model that made it
    request: str = ""  # what the model was asked. Private


class Visual(Record):
    """The editable file: change it, then run `saket visuals render`."""

    title: str
    kind: Kind
    size: Size
    pages: list[Page]
    credits: list[str] = Field(default_factory=list)  # one for each page, from the claims
    picture: Picture | None = None  # on the cover
