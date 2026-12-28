"""Which weekly edition a moment belongs to, in New York time."""

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

NEW_YORK = ZoneInfo("America/New_York")
SCHEDULED_START = time(21, 0)


@dataclass(frozen=True, order=True)
class Edition:
    monday: date

    @property
    def id(self) -> str:
        return self.monday.isoformat()

    @property
    def scheduled_start(self) -> datetime:
        return datetime.combine(self.monday, SCHEDULED_START, NEW_YORK)


def edition_for(moment: datetime) -> Edition:
    if moment.tzinfo is None:
        raise ValueError("a moment needs a timezone")
    local_day = moment.astimezone(NEW_YORK).date()
    return Edition(monday=local_day - timedelta(days=local_day.weekday()))
