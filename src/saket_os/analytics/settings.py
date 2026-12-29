from datetime import time
from enum import StrEnum
from pathlib import Path
from typing import Self

from pydantic import model_validator

from saket_os.research.settings import Count
from saket_os.settings import CONFIG, SettingsModel, load_settings

ANALYTICS_FILE = CONFIG / "analytics.toml"


class Where(StrEnum):
    """A place whose posts can be compared with each other."""

    INSTAGRAM = "instagram"  # Reels
    INSTAGRAM_POST = "instagram_post"  # carousels and pictures
    YOUTUBE = "youtube"
    X = "x"
    LINKEDIN = "linkedin"
    LINKEDIN_NEWSLETTER = "linkedin_newsletter"
    SUBSTACK = "substack"


class Age(StrEnum):
    DAY = "day"
    WEEK = "week"


class Window(SettingsModel):
    target_hours: Count
    from_hours: Count
    to_hours: Count

    @model_validator(mode="after")
    def around_the_target(self) -> Self:
        if not self.from_hours <= self.target_hours <= self.to_hours:
            raise ValueError("target_hours must be between from_hours and to_hours")
        return self


class AnalyticsSettings(SettingsModel):
    follow_days: Count
    fewest_posts: Count
    weeks_compared: Count
    experiment_every_days: Count
    report_time: time
    ages: dict[Age, Window]
    main_number: dict[Where, str]
    rhythm: dict[Where, tuple[int, int]]

    @model_validator(mode="after")
    def complete(self) -> Self:
        if set(self.ages) != set(Age) or set(self.main_number) != set(Where):
            raise ValueError("every age and every place needs its settings")
        if self.follow_days * 24 < self.ages[Age.WEEK].to_hours:
            raise ValueError("follow_days is too short to read results at seven days")
        return self


def load_analytics_settings(path: Path = ANALYTICS_FILE) -> AnalyticsSettings:
    return load_settings(path, AnalyticsSettings)
