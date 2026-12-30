"""What a visual says, page by page. This is the file the owner can edit. Code does the drawing."""

import re
from enum import StrEnum
from typing import Annotated

from pydantic import Field, field_validator
from pydantic.json_schema import SkipJsonSchema

from saket_os.evidence import Record


class Size(StrEnum):
    PORTRAIT = "portrait"
    SQUARE = "square"
    WIDE = "wide"


class Kind(StrEnum):
    CAROUSEL = "carousel"
    STORY = "story"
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
    # For stories
    FULL = "full"  # the picture fills the page
    SPLIT = "split"  # half picture, half words
    TYPE = "type"  # only words, very large
    FIGURE = "figure"  # one number
    CHAT = "chat"
    VERSUS = "versus"  # two halves against each other
    LIST = "list"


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


# Illustrations. A model composes them from shapes, and code draws them.


class Draws(StrEnum):
    RECT = "rect"
    ELLIPSE = "ellipse"
    PATH = "path"


PATH = re.compile(r"[MLHVCSQTAZmlhvcsqtaz0-9eE+\-.,\s]*")
MOST_PATH = 2000


class Shape(Record):
    draws: Draws
    x: float  # the left edge
    y: float  # the top edge
    width: float
    height: float
    round: float  # the corners of a rect
    path: str  # SVG path data, for a path
    fill: str  # a colour's name, or empty
    line: str  # the same, for its outline
    line_width: float
    opacity: Annotated[float, Field(ge=0, le=1)]

    @field_validator("path")
    @classmethod
    def only_path_data(cls, value: str) -> str:
        if len(value) > MOST_PATH or not PATH.fullmatch(value):
            raise ValueError("a path has only SVG path commands and numbers")
        return value


class Figure(Record):
    """Somebody or something that appears on several pages and must look the same each time."""

    name: str
    width: float
    height: float
    shapes: list[Shape]


class Placed(Record):
    figure: str
    x: float
    y: float
    scale: float
    mirrored: bool


class Art(Record):
    """One page's illustration. The shapes come first, then the figures, then what is in front."""

    background: str
    shapes: list[Shape]
    figures: list[Placed]
    front: list[Shape]


class Page(Record):
    layout: Layout
    heading: str
    body: str
    columns: list[str]  # of a table
    items: list[Item]
    arrows: list[Arrow]
    claim_ids: list[str]
    alt_text: str
    # Only stories have these, so other visuals' models aren't asked for them.
    beat: SkipJsonSchema[str] = ""  # what this page does in the story
    marked: SkipJsonSchema[str] = ""  # the words of the heading that stand out
    scene: SkipJsonSchema[str] = ""  # what its picture shows, in words
    tone: SkipJsonSchema[str] = ""  # a background by name, or the look's own
    art: SkipJsonSchema[Art | None] = None
    picture: SkipJsonSchema[Picture | None] = None  # a photo instead of an illustration


class Plan(Record):
    """What a model answers."""

    title: str
    pages: list[Page]


class Arc(StrEnum):
    """The kinds of story. Each one needs its own order of beats."""

    REAL_STORY = "real_story"
    DISCOVERY = "discovery"
    PROBLEM_SOLUTION = "problem_solution"
    BEFORE_AFTER = "before_after"
    MYTH_REALITY = "myth_reality"
    PERSONAL_INSIGHT = "personal_insight"
    CASE_STUDY = "case_study"
    PRACTICAL_LIST = "practical_list"
    TECHNICAL = "technical"


class Topic(StrEnum):
    """What a story is about, so that results can be compared by it."""

    TOOLS = "tools"
    AGENTS = "agents"
    SAFETY = "safety"
    WORK = "work"
    MONEY = "money"
    HEALTH = "health"
    POLICY = "policy"
    ENGINEERING = "engineering"
    RESEARCH = "research"
    OTHER = "other"


class Story(Record):
    """What a storytelling carousel has besides its pages."""

    arc: Arc
    topic: str = ""
    look: str  # a template from config/visuals.toml
    audience: str
    language: str
    hooks: list[str]  # other openings. The one in use is the first page's heading
    caption: str
    hashtags: list[str]
    cast: list[Figure] = Field(default_factory=list)
    to_check: list[str] = Field(default_factory=list)  # what no source clearly supports


class Visual(Record):
    """The editable file: change it, then run `saket visuals render`."""

    title: str
    kind: Kind
    size: Size
    pages: list[Page]
    credits: list[str] = Field(default_factory=list)  # one for each page, from the claims
    picture: Picture | None = None  # on the cover
    story: Story | None = None
