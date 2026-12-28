"""Searches public posts with the X API. X charges for every post and author it returns."""

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any, Protocol

from saket_os.errors import OwnerError, UncertainError
from saket_os.evidence import Record
from saket_os.http import Http, bearer
from saket_os.spending import Account, XPrices

ADDRESS = "https://api.x.com/2/tweets"
FARTHEST_BACK = timedelta(days=7) - timedelta(minutes=5)  # X refuses anything older
FIELDS = {
    "tweet.fields": "created_at,public_metrics,lang,entities,note_tweet",
    "expansions": "author_id",
    "user.fields": "username,public_metrics",
}


class Numbers(Record):
    """What X said, or nothing. A number X didn't send is never taken for zero."""

    likes: int | None = None
    reposts: int | None = None
    replies: int | None = None
    quotes: int | None = None
    bookmarks: int | None = None
    views: int | None = None


class Post(Record):
    id: str
    handle: str
    followers: int | None
    published: datetime
    observed: datetime
    text: str
    language: str
    links: list[str]
    numbers: Numbers

    @property
    def url(self) -> str:
        return f"https://x.com/{self.handle}/status/{self.id}"


class XApi(Protocol):
    def search(self, query: str, since: datetime, most: int) -> list[Post]: ...

    def look_up(self, ids: Sequence[str]) -> list[Post]:
        """The posts that still exist, with their numbers now."""
        ...


@dataclass
class LiveX:
    token: str
    account: Account
    prices: XPrices
    http: Http = field(default_factory=lambda: Http("X"))

    def search(self, query: str, since: datetime, most: int) -> list[Post]:
        oldest = max(since, self.account.now() - FARTHEST_BACK).astimezone(UTC)
        return self._read(
            f"{ADDRESS}/search/recent",
            {
                "query": query,
                "start_time": oldest.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "max_results": str(most),
                "sort_order": "relevancy",
            },
            most,
        )

    def look_up(self, ids: Sequence[str]) -> list[Post]:
        return self._read(ADDRESS, {"ids": ",".join(ids)}, len(ids)) if ids else []

    def _read(self, url: str, params: dict[str, str], most: int) -> list[Post]:
        wanted = most * (self.prices.usd_per_post + self.prices.usd_per_author)
        set_aside = self.account.set_aside(wanted)
        if set_aside.usd < wanted:
            self.account.correct(set_aside, Decimal(0))
            raise OwnerError("What is left of this month's limit for x doesn't cover a search")
        try:
            answer = self.http.json(
                "GET", url, repeatable=False, headers=bearer(self.token), params=params | FIELDS
            )
        except UncertainError:
            raise  # it may have been charged, so the money stays set aside
        except Exception:
            self.account.correct(set_aside, Decimal(0))
            raise
        found = answer.get("data") or []
        authors = {user["id"]: user for user in (answer.get("includes") or {}).get("users") or []}
        cost = len(found) * self.prices.usd_per_post + len(authors) * self.prices.usd_per_author
        self.account.correct(set_aside, cost)
        now = self.account.now()
        return [post for item in found if (post := _post(item, authors, now))]


def _post(item: dict[str, Any], authors: dict[str, Any], now: datetime) -> Post | None:
    author = authors.get(item.get("author_id", ""))
    if not author or not item.get("created_at"):
        return None
    counts = item.get("public_metrics") or {}
    links = [
        link.get("unwound_url") or link.get("expanded_url") or ""
        for link in (item.get("entities") or {}).get("urls") or []
    ]
    return Post(
        id=item["id"],
        handle=author["username"],
        followers=(author.get("public_metrics") or {}).get("followers_count"),
        published=datetime.fromisoformat(item["created_at"]),
        observed=now,
        text=(item.get("note_tweet") or {}).get("text") or item.get("text", ""),
        language=item.get("lang", ""),
        links=[link for link in links if link.startswith("https://") and "//x.com/" not in link],
        numbers=Numbers(
            likes=counts.get("like_count"),
            reposts=counts.get("retweet_count"),
            replies=counts.get("reply_count"),
            quotes=counts.get("quote_count"),
            bookmarks=counts.get("bookmark_count"),
            views=counts.get("impression_count"),
        ),
    )
