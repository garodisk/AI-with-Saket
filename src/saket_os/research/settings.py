from datetime import time
from enum import StrEnum
from pathlib import Path
from typing import Annotated, Self

from pydantic import AfterValidator, Field, model_validator

from saket_os.evidence import SourceKind
from saket_os.research.answers import Audience, Language
from saket_os.settings import CONFIG, SettingsModel, load_settings

RESEARCH_FILE = CONFIG / "research.toml"
SOURCES_FILE = CONFIG / "sources.toml"


def _ordered(pair: tuple[int, int]) -> tuple[int, int]:
    if not 0 < pair[0] <= pair[1]:
        raise ValueError("needs a smaller and a larger number, such as [600, 900]")
    return pair


Range = Annotated[tuple[int, int], AfterValidator(_ordered)]
Count = Annotated[int, Field(gt=0)]


class Schedule(SettingsModel):
    monday_start: time
    first_edition_days: Count
    longest_window_days: Count


class Use(SettingsModel):
    web_search: bool
    videos: bool
    paid_x_api: bool  # X itself
    paid_x_search: bool  # Grok, through the provider of `search_x`


class Limits(SettingsModel):
    candidates: Count
    events: Count
    sources_per_event: Count
    first_sources_per_event: Count
    characters_per_source: Count
    x_posts: Count
    discussions: Count
    instagram_posts: Count
    reported_x_posts: Count


class Writing(SettingsModel):
    report_words: Range
    summary_words_max: Count
    developments_max: Count
    newsletter_words: Range
    ideas: Range
    carousel_ideas: Range
    idea_shortlist: Count


class Videos(SettingsModel):
    shown: Count
    most_per_channel: Count
    shortest_minutes: float = Field(ge=0)
    watched: Count
    minutes_each: Count
    minutes_total: Count


class Who(StrEnum):
    COMPANY = "company"
    PROJECT = "project"
    RESEARCH = "research"
    FOUNDER = "founder"
    ENGINEER = "engineer"
    EDUCATOR = "educator"
    PODCAST = "podcast"
    INVESTOR = "investor"
    NEWS = "news"


class Feed(SettingsModel):
    name: str
    url: str = Field(pattern=r"^https://")
    kind: SourceKind
    who: Who
    audience: Audience
    language: Language = Language.ENGLISH
    priority: int = Field(default=2, ge=1, le=3)
    only_ai: bool = False  # it covers other things too, so keep what mentions AI
    links_elsewhere: bool = False  # a list of other sites' pages, so credit those sites


LONGEST_X_QUERY = 512
NOT_COPIES = "-is:retweet -is:reply"
Handle = Annotated[str, Field(pattern=r"^[A-Za-z0-9_]{1,15}$")]


class XSearchPlan(SettingsModel):
    name: str
    every_days: Annotated[int, Field(gt=0, le=7)]  # X's search only reaches back seven days
    posts: Annotated[int, Field(ge=10, le=100)]  # the fewest and most X returns for one search

    @property
    def full_query(self) -> str:
        raise NotImplementedError

    @model_validator(mode="after")
    def fits(self) -> Self:
        if len(self.full_query) > LONGEST_X_QUERY:
            raise ValueError(f"X allows {LONGEST_X_QUERY} characters in a search. Split this one")
        return self


class XWatch(XSearchPlan):
    """Accounts we follow closely."""

    handles: tuple[Handle, ...] = Field(min_length=1)

    @property
    def full_query(self) -> str:
        return f"({' OR '.join(f'from:{handle}' for handle in self.handles)}) {NOT_COPIES}"


class XOpen(XSearchPlan):
    """A search of all of X, to find people nobody listed."""

    query: str

    @property
    def full_query(self) -> str:
        return f"{self.query} {NOT_COPIES}"


class XSources(SettingsModel):
    watch: tuple[XWatch, ...] = ()
    open: tuple[XOpen, ...] = ()

    @property
    def plans(self) -> tuple[XSearchPlan, ...]:
        return (*self.watch, *self.open)


Weight = Annotated[float, Field(ge=0)]


class XWeights(SettingsModel):
    reactions: Weight
    speed: Weight
    response: Weight
    beyond_followers: Weight
    author: Weight
    about_ai: Weight
    substance: Weight


class XRanking(SettingsModel):
    searches_per_collection: Count
    most: Count
    least_from_open_search: int = Field(ge=0)
    most_per_author: Count
    confirm: int = Field(ge=0)
    ai_words: tuple[str, ...]
    skip_words: tuple[str, ...]
    weights: XWeights


class InstagramSources(SettingsModel):
    creators: tuple[str, ...] = ()
    products: tuple[str, ...] = ()
    storytelling: tuple[str, ...] = ()


class SourceSettings(SettingsModel):
    feeds: tuple[Feed, ...] = Field(min_length=1)
    x: XSources
    instagram: InstagramSources = InstagramSources()


class ResearchSettings(SettingsModel):
    schedule: Schedule
    use: Use
    limits: Limits
    writing: Writing
    videos: Videos
    x: XRanking


def load_research_settings(path: Path = RESEARCH_FILE) -> ResearchSettings:
    return load_settings(path, ResearchSettings)


def load_sources(path: Path = SOURCES_FILE) -> SourceSettings:
    return load_settings(path, SourceSettings)
