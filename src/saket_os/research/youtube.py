"""How long new videos are and which are being watched, from the YouTube Data API. Free.

Without a key, videos are still found through their channels' feeds, in the order they came.
"""

import re
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Protocol

from pydantic import Field

from saket_os.errors import OwnerError
from saket_os.evidence import Record, SourceKind
from saket_os.http import Http
from saket_os.research.collect import Candidate, Gap, GapReason
from saket_os.research.settings import Videos
from saket_os.usage import Line, Meter, Paid

ADDRESS = "https://www.googleapis.com/youtube/v3/videos"
AT_ONCE = 50
UNITS = 1  # for one videos.list request, out of 10,000 free units a day
VIDEO_ID = re.compile(r"(?:[?&]v=|/shorts/)([\w-]{11})")
LENGTH = re.compile(r"P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?")


@dataclass(frozen=True)
class VideoFacts:
    minutes: float
    views: int | None
    finished: bool  # false for a live stream that is running or still to come


class YouTube(Protocol):
    def facts(self, ids: Sequence[str]) -> dict[str, VideoFacts]: ...


@dataclass
class LiveYouTube:
    key: str
    http: Http = field(default_factory=lambda: Http("YouTube"))
    meter: Meter | None = None

    def facts(self, ids: Sequence[str]) -> dict[str, VideoFacts]:
        found = {}
        for start in range(0, len(ids), AT_ONCE):
            line = Line(service="youtube", sign_in="free_key", paid=Paid.FREE)
            line.units["quota units"] = UNITS
            with (self.meter or Meter()).timed(line, lambda: self.http.repeats):
                answer = self.http.json(
                    "GET",
                    ADDRESS,
                    headers={"x-goog-api-key": self.key},
                    params={
                        "part": "contentDetails,statistics,snippet",
                        "id": ",".join(ids[start : start + AT_ONCE]),
                        "maxResults": str(AT_ONCE),
                    },
                )
            for item in answer.get("items") or []:
                views = (item.get("statistics") or {}).get("viewCount")
                live = (item.get("snippet") or {}).get("liveBroadcastContent", "none")
                found[item["id"]] = VideoFacts(
                    minutes=_minutes((item.get("contentDetails") or {}).get("duration", "")),
                    views=None if views is None else int(views),
                    finished=live == "none",
                )
        return found


def _minutes(length: str) -> float:
    match = LENGTH.fullmatch(length)
    if not match:
        return 0
    days, hours, minutes, seconds = (int(part or 0) for part in match.groups())
    return days * 1440 + hours * 60 + minutes + seconds / 60


class ChosenVideos(Record):
    """Which videos the model may choose from. View counts aren't kept: YouTube limits that."""

    ids: list[str]  # of candidates, the most watched each day first
    minutes: dict[str, float] = Field(default_factory=dict)
    gaps: list[Gap] = Field(default_factory=list)


def choose_videos(
    open_youtube: Callable[[], YouTube],
    items: Sequence[Candidate],
    settings: Videos,
    now: datetime,
) -> ChosenVideos:
    videos = {
        match[1]: item
        for item in items
        if item.kind is SourceKind.VIDEO and (match := VIDEO_ID.search(item.url))
    }
    everything = [item.id for item in items if item.kind is SourceKind.VIDEO]
    if not videos:
        return ChosenVideos(ids=everything)
    try:
        facts = open_youtube().facts(list(videos))
    except OwnerError as error:
        missing = "SAKET_YOUTUBE_API_KEY" in str(error)
        reason = GapReason.NO_CREDENTIAL if missing else GapReason.PROVIDER_FAILED
        gap = Gap(source="YouTube video lengths", reason=reason)
        return ChosenVideos(ids=everything, gaps=[gap])

    def views_a_day(name: str) -> float:
        days = max(1.0, (now - videos[name].published).total_seconds() / 86_400)
        return (facts[name].views or 0) / days

    fit = [
        name
        for name, about in facts.items()
        if name in videos and about.finished and about.minutes >= settings.shortest_minutes
    ]
    channels: Counter[str] = Counter()
    chosen = []
    for name in sorted(fit, key=views_a_day, reverse=True):
        if channels[videos[name].publisher] < settings.most_per_channel:
            channels[videos[name].publisher] += 1
            chosen.append(name)
    return ChosenVideos(
        ids=[videos[name].id for name in chosen[: settings.shown]],
        minutes={videos[name].id: round(facts[name].minutes, 1) for name in chosen},
    )
