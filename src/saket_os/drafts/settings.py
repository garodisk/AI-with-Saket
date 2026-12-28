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


class Newsletters(SettingsModel):
    words: Range


class LinkedInPosts(SettingsModel):
    count: Count
    words: Range


class XPosts(SettingsModel):
    count: Count
    max_characters: Count


class VideoScript(SettingsModel):
    words: Range
    hooks: Count


class Experience(SettingsModel):
    patterns: tuple[Annotated[str, AfterValidator(_pattern)], ...]


class DraftSettings(SettingsModel):
    after_research: bool
    substack: Newsletters
    linkedin_newsletter: Newsletters
    linkedin_posts: LinkedInPosts
    x_posts: XPosts
    video_script: VideoScript
    claims_of_experience: Experience


def load_draft_settings(path: Path = DRAFTS_FILE) -> DraftSettings:
    return load_settings(path, DraftSettings)
