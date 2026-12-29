from enum import StrEnum
from pathlib import Path
from typing import Annotated

from pydantic import Field, model_validator

from saket_os.settings import CONFIG, SettingsModel, load_settings
from saket_os.visuals.plan import Size

VISUALS_FILE = CONFIG / "visuals.toml"
Colour = Annotated[str, Field(pattern=r"^#[0-9A-Fa-f]{6}$")]


class Colours(SettingsModel):
    page: Colour
    panel: Colour
    ink: Colour
    soft: Colour
    line: Colour
    quiet: Colour
    accent: Colour


class Marks(StrEnum):
    COLOUR = "colour"  # the words that stand out have another colour
    MARKER = "marker"  # or a marker's line behind them


class Look(SettingsModel):
    """A template for storytelling carousels."""

    about: str
    tones: Annotated[list[str], Field(min_length=3)]
    art: str
    marks: Marks
    grid: bool = False


class StorySettings(SettingsModel):
    usual_slides: int = Field(ge=4, le=12)
    never: tuple[str, ...]


class VisualSettings(SettingsModel):
    name: str
    ending: str
    most_pages: int = Field(ge=3, le=20)
    light: Colours
    dark: Colours
    sizes: dict[Size, tuple[int, int]]
    most_slides: int = Field(ge=4, le=20)
    looks: dict[str, Look]
    tones: dict[str, Colours]
    paints: dict[str, Colour]
    story: StorySettings

    @model_validator(mode="after")
    def looks_have_their_tones(self) -> "VisualSettings":
        for name, look in self.looks.items():
            if unknown := set(look.tones) - set(self.tones):
                raise ValueError(f"the look {name} names tones that don't exist: {unknown}")
        return self

    def tone(self, look: str, number: int, of: int) -> str:
        """The background of a page, by its place in the story."""
        tones = self.looks[look].tones
        if number == 1 or number == of:
            return tones[0 if number == 1 else -1]
        between = tones[1:-1]
        return between[(number - 2) % len(between)]


def looks_in_words() -> dict[str, str]:
    return {name: look.about for name, look in load_visual_settings().looks.items()}


def load_visual_settings(path: Path = VISUALS_FILE) -> VisualSettings:
    return load_settings(path, VisualSettings)
