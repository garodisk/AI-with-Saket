"""A made-up Buffer, for offline runs. Nothing is sent anywhere."""

import hashlib
from collections.abc import Callable
from datetime import datetime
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

    def upload(self, file: Path, most_wait_seconds: float) -> str:
        return f"made-up-{file.stat().st_size}"

    def create(self, channel: str, public: Public, asset: str) -> str:
        return "made-up-" + hashlib.sha256(public.model_dump_json().encode()).hexdigest()[:10]

    def find(self, channel: str, text: str, since: datetime) -> list[str]:
        return []

    def look(self, post: str) -> Seen:
        return Seen(BufferState.PUBLISHED, f"https://example.com/{post}", self.now())

    def results(self, since: datetime) -> list[Result]:
        return []
