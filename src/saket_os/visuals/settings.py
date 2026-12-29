from pathlib import Path
from typing import Annotated

from pydantic import Field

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


class VisualSettings(SettingsModel):
    name: str
    ending: str
    most_pages: int = Field(ge=3, le=20)
    light: Colours
    dark: Colours
    sizes: dict[Size, tuple[int, int]]


def load_visual_settings(path: Path = VISUALS_FILE) -> VisualSettings:
    return load_settings(path, VisualSettings)
