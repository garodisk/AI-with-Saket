from enum import StrEnum
from pathlib import Path
from typing import Annotated

from pydantic import Field

from saket_os.research.settings import Count
from saket_os.settings import CONFIG, SettingsModel, load_settings

PUBLISHING_FILE = CONFIG / "publishing.toml"


class Service(StrEnum):
    """Buffer's names for them."""

    INSTAGRAM = "instagram"
    YOUTUBE = "youtube"
    X = "twitter"
    LINKEDIN = "linkedin"
    SUBSTACK = "substack"


class Send(StrEnum):
    DRAFT = "draft"
    SCHEDULE = "schedule"
    BY_HAND = "by_hand"


class Visibility(StrEnum):
    PUBLIC = "public"
    UNLISTED = "unlisted"
    PRIVATE = "private"


class ChannelSettings(SettingsModel):
    service: Service
    name: str
    send: Send
    visibility: Visibility = Visibility.PUBLIC


class PublishingSettings(SettingsModel):
    most_wait_minutes: Count
    channels: dict[Annotated[str, Field(pattern=r"^[a-z][a-z0-9]{0,14}$")], ChannelSettings]


def load_publishing_settings(path: Path = PUBLISHING_FILE) -> PublishingSettings:
    return load_settings(path, PublishingSettings)
