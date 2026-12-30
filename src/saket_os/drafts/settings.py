import re
from pathlib import Path
from typing import Annotated

from pydantic import AfterValidator

from saket_os.research.settings import Count, Range
from saket_os.settings import CONFIG, SettingsModel, load_settings

DRAFTS_FILE = CONFIG / "drafts.toml"


def _pattern(text: str) -> str:
    try:
        re.compile(text)
    except re.error:
        raise ValueError("isn't a regular expression") from None
    return text


class Newsletter(SettingsModel):
    words: Range
    stories: Count
    pictures: Count  # besides the cover
    perspective: str
    recommended: str


class LinkedInPosts(SettingsModel):
    count: Count
    words: Range


class XPosts(SettingsModel):
    count: Count
    max_characters: Count


class VideoScript(SettingsModel):
    words: Range
    hooks: Count


class Phrases(SettingsModel):
    patterns: tuple[Annotated[str, AfterValidator(_pattern)], ...]


class DraftSettings(SettingsModel):
    after_research: bool
    newsletter: Newsletter
    linkedin_posts: LinkedInPosts
    x_posts: XPosts
    video_script: VideoScript
    claims_of_experience: Phrases
    claims_of_opinion: Phrases


def load_draft_settings(path: Path = DRAFTS_FILE) -> DraftSettings:
    return load_settings(path, DraftSettings)
