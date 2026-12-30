"""The shapes models must answer in. Every field is required, which all providers support."""

from enum import StrEnum

from saket_os.evidence import Confidence, Nature, Passage, Record
from saket_os.visuals.plan import Arc


class FoundPage(Record):
    url: str
    title: str
    publisher: str
    published: str


class FoundPages(Record):
    pages: list[FoundPage]


class Event(Record):
    title: str
    why_it_matters: str
    headline_ids: list[str]


class Selection(Record):
    events: list[Event]


class FirstPages(Record):
    link_ids: list[str]


class VideoNote(Record):
    at: str
    text: str


class VideoNotes(Record):
    notes: list[VideoNote]


class FoundPost(Record):
    url: str
    published: str
    text: str
    event: int


class FoundPosts(Record):
    posts: list[FoundPost]


class Discussed(Record):
    url: str
    published: str
    text: str
    about: str


class Discussions(Record):
    posts: list[Discussed]


class ClaimFound(Record):
    text: str
    source_id: str
    quote: str
    nature: Nature
    confidence: Confidence
    caveat: str


class ClaimList(Record):
    claims: list[ClaimFound]


class Section(Record):
    heading: str
    passages: list[Passage]


class Report(Record):
    title: str
    sections: list[Section]


class Development(Record):
    headline: str
    what_changed: Passage
    who_benefits: Passage
    try_this: str


class Summary(Record):
    developments: list[Development]
    decisions_needed: list[str]


class Signal(StrEnum):
    NEW = "new"
    REPEATED = "repeated"
    UNCLEAR = "unclear"


class Theme(Record):
    name: str
    evidence: Passage
    counterexample: Passage
    signal: Signal


class Trends(Record):
    themes: list[Theme]


class Concept(Record):
    name: str
    plain: str
    deeper: str
    read_next_source_id: str
    question: str


class Learning(Record):
    concepts: list[Concept]


class Experiment(Record):
    title: str
    question: str
    claim_ids: list[str]
    needed: str
    steps: list[str]
    expect: str
    judge: str
    minutes: int
    cost: str


class Experiments(Record):
    experiments: list[Experiment]


class Audience(StrEnum):
    GENERAL = "general"
    PROFESSIONALS = "professionals"
    ENGINEERS = "engineers"


class Language(StrEnum):
    ENGLISH = "english"
    HINDI = "hindi"
    HINGLISH = "hinglish"


class Format(StrEnum):
    VIDEO = "video"
    LINKEDIN = "linkedin"
    X = "x"


class Effort(StrEnum):
    SMALL = "small"
    MEDIUM = "medium"
    LARGE = "large"


class Idea(Record):
    title: str
    outcome: str
    audience: Audience
    language: Language
    format: Format
    angle: str
    proof: str
    claim_ids: list[str]
    effort: Effort
    shelf_life: str
    confidence: Confidence


class Pick(Record):
    title: str
    why: str


class Ideas(Record):
    ideas: list[Idea]
    shortlist: list[Pick]
    reason_for_shortfall: str


class CarouselIdea(Record):
    title: str
    hooks: list[str]
    audience: Audience
    language: Language
    tone: str
    appeal: str
    why_share: str
    arc: Arc
    slides: int
    beats: list[str]
    look: str
    claim_ids: list[str]
    ask_owner: str  # what only the owner could add


class CarouselIdeas(Record):
    ideas: list[CarouselIdea]  # the strongest first
    reason_for_shortfall: str


class Newsletter(Record):
    subject: str
    opening: str
    sections: list[Section]
    closing: str
