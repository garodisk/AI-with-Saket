"""Which weekly edition a moment belongs to, in New York time."""

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

NEW_YORK = ZoneInfo("America/New_York")


@dataclass(frozen=True, order=True)
class Edition:
    monday: date

    @property
    def id(self) -> str:
        return self.monday.isoformat()

    def scheduled_start(self, at: time) -> datetime:
        """`at` is monday_start in config/research.toml."""
        return datetime.combine(self.monday, at, NEW_YORK)


def edition_for(moment: datetime) -> Edition:
    if moment.tzinfo is None:
        raise ValueError("a moment needs a timezone")
    local_day = moment.astimezone(NEW_YORK).date()
    return Edition(monday=local_day - timedelta(days=local_day.weekday()))
