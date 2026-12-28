from pathlib import Path
from typing import Annotated

from pydantic import Field

from saket_os.research.answers import Language
from saket_os.research.settings import Count
from saket_os.settings import CONFIG, SettingsModel, load_settings

INBOX_FILE = CONFIG / "inbox.toml"

NoneOrMore = Annotated[int, Field(ge=0)]


class ItemDrafts(SettingsModel):
    linkedin_posts: NoneOrMore
    x_posts: NoneOrMore
    video_scripts: Annotated[int, Field(ge=0, le=1)]
    script_language: Language


class InboxSettings(SettingsModel):
    settle_minutes: NoneOrMore
    most_items_per_run: Count
    most_links_per_item: Count
    max_note_characters: Count
    max_export_characters: Count
    max_file_megabytes: Count
    drafts: ItemDrafts


def load_inbox_settings(path: Path = INBOX_FILE) -> InboxSettings:
    return load_settings(path, InboxSettings)
