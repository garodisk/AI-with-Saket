"""Made-up posts for offline runs. Every search finds the same ones."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta

from saket_os.research.x_api import Numbers, Post

POSTS = (
    ("made_up_lab", 900_000, "Our made-up model Lantern 2 reads long documents with AI.", 4000),
    (
        "made_up_builder",
        800,
        "I tested the made-up AI agent PaperKite on my own receipts. "
        "It sorted 57 of 60 receipts and missed the handwritten ones.",
        2500,
    ),
    ("made_up_crowd", 50, "AI giveaway! Like and repost to win a made-up GPU.", 90_000),
)


@dataclass(frozen=True)
class MadeUpX:
    now: Callable[[], datetime]

    def search(self, query: str, since: datetime, most: int) -> list[Post]:
        del query, since, most
        return [self._post(number) for number in range(len(POSTS))]

    def look_up(self, ids: Sequence[str]) -> list[Post]:
        return [self._post(0).model_copy(update={"id": name}) for name in ids]

    def _post(self, number: int) -> Post:
        handle, followers, text, likes = POSTS[number]
        return Post(
            id=str(2_000_000_000_000_000_001 + number),
            handle=handle,
            followers=followers,
            published=self.now() - timedelta(days=1 + number),
            observed=self.now(),
            text=text,
            language="en",
            links=[],
            numbers=Numbers(likes=likes, reposts=likes // 10, replies=likes // 20),
        )
