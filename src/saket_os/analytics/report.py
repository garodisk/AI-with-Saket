"""The weekly report. Arithmetic and plain sentences, with no model."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from statistics import median

from saket_os.analytics.results import Track
from saket_os.analytics.settings import Age, AnalyticsSettings, Where
from saket_os.editions import NEW_YORK, Edition, edition_for
from saket_os.publishing.posts import About

NAMES = {
    Where.INSTAGRAM: "Instagram Reels",
    Where.INSTAGRAM_POST: "Instagram carousels and pictures",
    Where.YOUTUBE: "YouTube",
    Where.X: "X",
    Where.LINKEDIN: "LinkedIn posts",
    Where.LINKEDIN_NEWSLETTER: "LinkedIn newsletter",
    Where.SUBSTACK: "Substack",
}
AGES = {Age.DAY: "24 hours", Age.WEEK: "seven days"}
LABELS = tuple(About.model_fields)


@dataclass(frozen=True)
class Group:
    label: str  # such as "audience"
    value: str  # such as "engineers"
    posts: int
    middle: float
    enough: bool


def shown(number: float) -> str:
    return f"{number:,.0f}" if number == int(number) else f"{number:,.1f}"


def main_number(track: Track, age: Age, settings: AnalyticsSettings) -> float | None:
    snapshot = track.seen.get(age)
    return snapshot.numbers.get(settings.main_number[track.where]) if snapshot else None


def compared(
    tracks: Sequence[Track], where: Where, age: Age, settings: AnalyticsSettings
) -> list[Group]:
    """The middle result of posts of the same age in one place, for each label that differs."""
    measured = [
        (track.about, number)
        for track in tracks
        if track.where is where
        and track.about
        and (number := main_number(track, age, settings)) is not None
    ]
    groups = []
    for label in LABELS:
        by_value: dict[str, list[float]] = {}
        for about, number in measured:
            if value := about.labels().get(label):  # not every post has every label
                by_value.setdefault(value, []).append(number)
        if len(by_value) < 2:
            continue
        groups += [
            Group(
                label, value, len(numbers), median(numbers), len(numbers) >= settings.fewest_posts
            )
            for value, numbers in sorted(by_value.items())
        ]
    return groups


@dataclass(frozen=True)
class Report:
    week: Edition
    now: datetime
    tracks: Sequence[Track]
    settings: AnalyticsSettings
    collected: datetime | None
    expected: datetime  # a reading from before this is old

    @property
    def week_ends(self) -> datetime:
        return Edition(self.week.monday + timedelta(days=7)).scheduled_start(datetime.min.time())

    @property
    def recent(self) -> list[Track]:
        first = self.week_ends - timedelta(weeks=self.settings.weeks_compared)
        return [track for track in self.tracks if first <= track.published < self.week_ends]

    @property
    def measured(self) -> int:
        """Posts in this report that have results. Without any there is nothing to learn from."""
        ages = self.settings.ages
        return sum(
            any(main_number(track, age, self.settings) is not None for age in ages)
            for track in self.recent
        )

    def facts(self) -> str:
        """Everything but the experiment. A proposal may use these figures and no others."""
        parts = [f"# Week of {self.week.monday:%d %B %Y}", self._read_at()]
        for heading, lines in (
            ("Pieces this week, so far", self._rhythm()),
            ("New results", self._new_results()),
            ("Compared, at about seven days", self._comparisons()),
            ("Missing", self._missing()),
        ):
            parts += [f"## {heading}", "\n".join(f"- {line}" for line in lines) or "Nothing yet."]
        return "\n\n".join(parts) + "\n"

    def _read_at(self) -> str:
        if self.collected is None:
            return "Buffer's numbers have never been read."
        read = f"Buffer's numbers were read on {_when(self.collected)}."
        if self.collected < self.expected:
            read += " Newer posts and numbers are missing: the daily reading isn't working."
        return read

    def _rhythm(self) -> list[str]:
        lines = []
        for where, (least, most) in self.settings.rhythm.items():
            places = {where}
            if where is Where.INSTAGRAM:
                places.add(Where.INSTAGRAM_POST)
            count = sum(
                track.where in places and edition_for(track.published) == self.week
                for track in self.tracks
            )
            wanted = f"{least} to {most}" if least != most else str(least)
            name = "Instagram" if where is Where.INSTAGRAM else NAMES[where]
            lines.append(f"{name}: {count}. The aim is {wanted}.")
        return lines

    def _new_results(self) -> list[str]:
        lines = []
        for track in self.recent:
            for age, snapshot in track.seen.items():
                if edition_for(snapshot.read) != self.week:
                    continue
                numbers = ", ".join(f"{k} {shown(v)}" for k, v in sorted(snapshot.numbers.items()))
                if snapshot.unclear:
                    numbers += f", {' and '.join(sorted(snapshot.unclear))} 0 or not reported"
                lines.append(
                    f"{NAMES[track.where]}, {_labels(track)}, after "
                    f"{track.hours(snapshot.at):.0f} hours (counts as {AGES[age]}): {numbers}. "
                    f'"{track.title}" {track.url}'.rstrip()
                )
        return lines

    def _comparisons(self) -> list[str]:
        lines = []
        for where in Where:
            for group in compared(self.recent, where, Age.WEEK, self.settings):
                few = "" if group.enough else " Too few to compare."
                lines.append(
                    f"{NAMES[where]}, {group.label} {group.value}: "
                    f"{shown(group.middle)} {self.settings.main_number[where]} in the middle, "
                    f"from {_posts(group.posts)}.{few}"
                )
        if lines:
            lines.append(
                f"Posts of the last {self.settings.weeks_compared} weeks. A difference here "
                "doesn't show its cause."
            )
        return lines

    def _missing(self) -> list[str]:
        lines = []
        for age, window in self.settings.ages.items():
            late = [
                track
                for track in self.recent
                if track.hours(self.now) > window.to_hours
                and main_number(track, age, self.settings) is None
            ]
            if late:
                lines.append(f"{_posts(len(late))} without numbers at {AGES[age]}.")
        if unlabelled := sum(track.about is None for track in self.recent):
            lines.append(
                f"{_posts(unlabelled)} not made with this program, so without labels to compare."
            )
        return lines + self._to_enter()

    def _to_enter(self) -> list[str]:
        """Numbers to enter by hand before the next report. Later is too late for some."""
        lines = []
        for track in self.recent:
            if track.where not in (Where.LINKEDIN, Where.LINKEDIN_NEWSLETTER, Where.SUBSTACK):
                continue
            number = self.settings.main_number[track.where]
            for age, window in self.settings.ages.items():
                opens = track.published + timedelta(hours=window.from_hours)
                closes = track.published + timedelta(hours=window.to_hours)
                soon = opens < self.now + timedelta(days=8) and self.now < closes
                if soon and main_number(track, age, self.settings) is None:
                    start = "now" if opens <= self.now else f"from {_when(opens)}"
                    lines.append(
                        f'"{track.title}", enter {start}, until {_when(closes)}: `uv run saket '
                        f"analytics add {track.id} {number}=… --mode production`"
                    )
        return lines


def _when(moment: datetime) -> str:
    return f"{moment.astimezone(NEW_YORK):%A %d %B, %H:%M} New York"


def _posts(count: int) -> str:
    return "1 post" if count == 1 else f"{count} posts"


def _labels(track: Track) -> str:
    if track.about is None:
        return "no labels"
    return " / ".join(track.about.labels().values())
