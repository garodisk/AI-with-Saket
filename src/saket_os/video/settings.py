from enum import StrEnum
from pathlib import Path
from typing import Annotated

from pydantic import Field

from saket_os.research.settings import Count
from saket_os.settings import CONFIG, SettingsModel, load_settings

VIDEO_FILE = CONFIG / "video.toml"

Seconds = Annotated[float, Field(ge=0)]
Share = Annotated[float, Field(ge=0, le=1)]
Colour = Annotated[str, Field(pattern=r"^#[0-9A-Fa-f]{6}$")]
Even = Annotated[int, Field(gt=0, multiple_of=2)]  # H.264 needs even sides


class Frame(SettingsModel):
    width: Even
    height: Even
    fps: Count


class CutRules(SettingsModel):
    longest_pause: Seconds
    pause_left: Seconds
    best_takes: bool
    take_likeness: Share
    cut_asides: bool
    most_cut_share: Share
    fillers: frozenset[str]
    protected: frozenset[str]


class CaptionSettings(SettingsModel):
    on: bool
    most_words: Count
    line_characters: Count
    center: Share
    size: Count
    spelling: dict[str, str]


class Look(SettingsModel):
    background: Colour
    panel: Colour
    text: Colour
    accent: Colour
    fonts: tuple[str, ...]


class CardSettings(SettingsModel):
    suggest: bool
    most: Count
    shortest_seconds: Seconds


class ZoomSettings(SettingsModel):
    suggest: bool
    most: Count
    scale: Annotated[float, Field(gt=1, le=1.5)]
    toward: Share


class Sound(SettingsModel):
    loudness: Annotated[float, Field(ge=-40, le=-5)]


class Through(StrEnum):
    PLAN = "plan"  # the owner's HeyGen plan, signed in through Codex on a Mac
    API = "api"  # an API key with its own balance, which costs extra money


class AvatarSettings(SettingsModel):
    through: Through
    avatar_id: str
    voice_id: str
    credits_per_minute: Annotated[float, Field(ge=0)]
    max_credits_per_video: Annotated[float, Field(ge=0)]
    usd_per_minute: Annotated[float, Field(ge=0)]
    max_usd_per_video: Annotated[float, Field(ge=0)]
    words_per_minute: Count
    codex_home: Path

    @property
    def unit(self) -> str:
        return "credits" if self.through is Through.PLAN else "usd"

    @property
    def per_minute(self) -> float:
        return self.credits_per_minute if self.through is Through.PLAN else self.usd_per_minute

    @property
    def most(self) -> float:
        return (
            self.max_credits_per_video if self.through is Through.PLAN else self.max_usd_per_video
        )


class VideoSettings(SettingsModel):
    frame: Frame
    cut: CutRules
    captions: CaptionSettings
    look: Look
    cards: CardSettings
    zoom: ZoomSettings
    sound: Sound
    avatar: AvatarSettings


def load_video_settings(path: Path = VIDEO_FILE) -> VideoSettings:
    return load_settings(path, VideoSettings)
