"""What a model answers for a newsletter, and for one part of it."""

from enum import StrEnum

from saket_os.evidence import Passage, Record


class Shows(StrEnum):
    NONE = "none"
    DIAGRAM = "diagram"
    CHART = "chart"
    COMPARISON = "comparison"
    INFOGRAPHIC = "infographic"


class PictureIdea(Record):
    kind: Shows
    shows: str


class Told(Record):
    """A story or the deep dive."""

    heading: str
    passages: list[Passage]
    picture: PictureIdea


class Worth(StrEnum):
    ARTICLE = "article"
    PAPER = "paper"
    TOOL = "tool"
    REPOSITORY = "repository"


class Recommended(Record):
    source_id: str
    kind: Worth
    why: str


class Issue(Record):
    title: str
    subjects: list[str]
    preview: str
    opening: list[Passage]
    opening_linkedin: list[Passage]
    stories: list[Told]
    deep_dive: Told
    recommended: list[Recommended]
    closing: list[Passage]
    closing_linkedin: list[Passage]
    questions: list[str]  # for the owner, who writes the perspective


class PartText(Record):
    heading: str
    passages: list[Passage]


class EmailWords(Record):
    subjects: list[str]
    preview: str


class RecommendedList(Record):
    items: list[Recommended]


class OwnParagraph(Record):
    text: str
    own_words: list[str]  # copied from what the owner wrote


class OwnPart(Record):
    part: str
    paragraphs: list[OwnParagraph]


class OwnParts(Record):
    parts: list[OwnPart]
