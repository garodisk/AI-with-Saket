"""A made-up Buffer, for offline runs. Nothing is sent anywhere."""

import hashlib
from collections.abc import Callable, Sequence
from datetime import datetime, timedelta
from pathlib import Path

from saket_os.publishing.buffer import BufferState, Channel, Result, Seen
from saket_os.publishing.posts import Public


class MadeUpPublisher:
    def __init__(self, now: Callable[[], datetime]) -> None:
        self.now = now

    def channels(self) -> list[Channel]:
        return [
            Channel(f"made-up-{service}", service, f"Made-up {service}", working=True)
            for service in ("instagram", "youtube", "twitter")
        ]

    def upload(self, name: str, film: bytes, most_wait_seconds: float) -> str:
        return f"made-up-{len(film)}"

    def create(self, channel: str, public: Public, assets: Sequence[str]) -> str:
        return "made-up-" + hashlib.sha256(public.model_dump_json().encode()).hexdigest()[:10]

    def find(self, channel: str, text: str, since: datetime) -> list[str]:
        return []

    def look(self, post: str) -> Seen:
        return Seen(BufferState.PUBLISHED, f"https://example.com/{post}", self.now())

    def results(self, since: datetime) -> list[Result]:
        """Six posts, a day and a week old. They have no labels, as if made in Buffer itself."""
        now = self.now()
        ages = (timedelta(hours=26), timedelta(days=7, hours=2))
        return [
            Result(
                id=f"made-up-{service}-{(now - age).date()}",
                url=f"https://example.com/{service}",
                text=f"A made-up {service} post",
                channel=f"made-up-{service}",
                published=now - age,
                numbers={"views": views, "impressions": views * 2, "reactions": views // 20},
                updated=now - timedelta(hours=1),
            )
            for age in ages
            for service, views in (("instagram", 900), ("youtube", 400), ("twitter", 300))
        ]


class MadeUpUploads:
    """A made-up YouTube, for offline runs."""

    def channels(self) -> list[Channel]:
        return [Channel("made-up-youtube", "youtube", "Made-up youtube", working=True)]

    def start(self, public: Public, size: int) -> str:
        return f"made-up-{size}"

    def send(self, session: str, film: Path) -> str:
        return session

    def finished(self, session: str, size: int) -> str | None:
        return session

    def look(self, video: str) -> Seen:
        return Seen(BufferState.WAITING)

    def results(self, videos: Sequence[str]) -> list[Result]:
        return []
