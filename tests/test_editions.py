from datetime import UTC, date, datetime, time

import pytest

from saket_os.editions import NEW_YORK, edition_for

NINE = time(21)


@pytest.mark.parametrize(
    ("moment", "monday"),
    [
        # Just before and after Monday midnight in New York, in winter.
        (datetime(2027, 1, 4, 4, 59, 59, tzinfo=UTC), date(2026, 12, 28)),
        (datetime(2027, 1, 4, 5, 0, 0, tzinfo=UTC), date(2027, 1, 4)),
        # The same in summer, when midnight is an hour earlier in UTC.
        (datetime(2027, 7, 5, 3, 59, 59, tzinfo=UTC), date(2027, 6, 28)),
        (datetime(2027, 7, 5, 4, 0, 0, tzinfo=UTC), date(2027, 7, 5)),
        # Around the clocks going forward on Sunday 14 March 2027.
        (datetime(2027, 3, 14, 7, 30, tzinfo=UTC), date(2027, 3, 8)),
        (datetime(2027, 3, 15, 3, 59, tzinfo=UTC), date(2027, 3, 8)),
        (datetime(2027, 3, 15, 4, 0, tzinfo=UTC), date(2027, 3, 15)),
        # Around the clocks going back on Sunday 7 November 2027.
        (datetime(2027, 11, 8, 4, 59, tzinfo=UTC), date(2027, 11, 1)),
        (datetime(2027, 11, 8, 5, 0, tzinfo=UTC), date(2027, 11, 8)),
        # A delayed Monday run that starts on Tuesday in UTC, and on Tuesday in New York.
        (datetime(2027, 1, 5, 2, 0, tzinfo=UTC), date(2027, 1, 4)),
        (datetime(2027, 1, 5, 6, 0, tzinfo=UTC), date(2027, 1, 4)),
    ],
)
def test_edition_is_the_monday_of_the_new_york_week(moment: datetime, monday: date) -> None:
    assert edition_for(moment).monday == monday


@pytest.mark.parametrize(
    ("day", "utc_start"),
    [
        (datetime(2027, 1, 4, 12, tzinfo=NEW_YORK), datetime(2027, 1, 5, 2, tzinfo=UTC)),
        (datetime(2027, 7, 5, 12, tzinfo=NEW_YORK), datetime(2027, 7, 6, 1, tzinfo=UTC)),
    ],
)
def test_scheduled_start_is_nine_in_the_evening_all_year(
    day: datetime, utc_start: datetime
) -> None:
    assert edition_for(day).scheduled_start(NINE) == utc_start


def test_id_is_the_monday() -> None:
    assert edition_for(datetime(2026, 12, 30, tzinfo=UTC)).id == "2026-12-28"


def test_a_moment_without_a_timezone_is_refused() -> None:
    with pytest.raises(ValueError, match="timezone"):
        edition_for(datetime(2026, 12, 28))  # noqa: DTZ001
