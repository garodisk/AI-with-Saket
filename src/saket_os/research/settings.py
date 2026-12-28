from datetime import time
from pathlib import Path
from typing import Annotated

from pydantic import AfterValidator, Field

from saket_os.evidence import SourceKind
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
    x: bool


class Limits(SettingsModel):
    candidates: Count
    events: Count
    sources_per_event: Count
    characters_per_source: Count
    videos: Count
    x_posts: Count


class Writing(SettingsModel):
    report_words: Range
    summary_words_max: Count
    developments_max: Count
    newsletter_words: Range
    ideas: Range
    idea_shortlist: Count


class Feed(SettingsModel):
    name: str
    url: str = Field(pattern=r"^https://")
    kind: SourceKind
    links_elsewhere: bool = False  # a list of other sites' pages, so credit those sites


class XSources(SettingsModel):
    handles: tuple[str, ...] = Field(max_length=20)


class SourceSettings(SettingsModel):
    feeds: tuple[Feed, ...] = Field(min_length=1)
    x: XSources


class ResearchSettings(SettingsModel):
    schedule: Schedule
    use: Use
    limits: Limits
    writing: Writing


def load_research_settings(path: Path = RESEARCH_FILE) -> ResearchSettings:
    return load_settings(path, ResearchSettings)


def load_sources(path: Path = SOURCES_FILE) -> SourceSettings:
    return load_settings(path, SourceSettings)
