"""Uploads an approved video straight to YouTube, and asks what became of it.

Starting a session makes nothing. The video exists once its last byte has arrived, and a session
keeps its answer. So after a break the program asks the session, and never has to guess.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime
from itertools import batched
from pathlib import Path
from typing import Any, Protocol

from saket_os.errors import OwnerError, ServiceError
from saket_os.google.sign_in import Access
from saket_os.http import CARRY_ON, Http
from saket_os.publishing.buffer import (
    SCIENCE_AND_TECHNOLOGY,
    BufferState,
    Channel,
    Result,
    Seen,
)
from saket_os.publishing.posts import Public
from saket_os.publishing.settings import Send, Service, Visibility

API = "https://www.googleapis.com/youtube/v3"
UPLOADS = "https://www.googleapis.com/upload/youtube/v3/videos"
MOST_IDS = 50  # in one question
HASHTAG = re.compile(r"#(\w+)")
NUMBERS = {"viewCount": "views", "likeCount": "reactions", "commentCount": "comments"}


class Uploader(Protocol):
    def channels(self) -> list[Channel]: ...
    def start(self, public: Public, size: int) -> str: ...
    def send(self, session: str, film: Path) -> str: ...
    def finished(self, session: str, size: int) -> str | None: ...
    def look(self, video: str) -> Seen: ...
    def results(self, videos: Sequence[str]) -> list[Result]: ...


@dataclass
class YouTubeUploads:
    access: Access
    http: Http = field(default_factory=lambda: Http("YouTube"))

    def _read(self, what: str, **query: str) -> list[dict[str, Any]]:
        found = self.http.json(
            "GET", f"{API}/{what}", params=query, headers=self.access.headers()
        ).get("items", [])
        return list(found)

    def channels(self) -> list[Channel]:
        """The one the sign-in belongs to. An account can have several, chosen when signing in."""
        return [
            Channel(item["id"], Service.YOUTUBE, item["snippet"]["title"], working=True)
            for item in self._read("channels", part="snippet", mine="true")
        ]

    def start(self, public: Public, size: int) -> str:
        """An address for this upload. It is a key of its own, so it is never shown."""
        response = self.http.send(
            "POST",
            UPLOADS,
            params={"uploadType": "resumable", "part": "snippet,status"},
            headers={
                **self.access.headers(),
                "X-Upload-Content-Length": str(size),
                "X-Upload-Content-Type": "video/mp4",
            },
            json=about_video(public),
        )
        address = response.headers.get("Location", "")
        if not address.startswith("https://"):
            raise ServiceError("YouTube", "gave no address for the upload")
        return address

    def send(self, session: str, film: Path) -> str:
        """Asks first how much is there, because an earlier try may have sent a part."""
        return _id(self.http.upload(session, film, self.access.headers, goes_on=True))

    def finished(self, session: str, size: int) -> str | None:
        """The video's ID, or nothing if some of it never arrived."""
        response = self.http.send(
            "PUT",
            session,
            headers={**self.access.headers(), "Content-Range": f"bytes */{size}"},
            accept=frozenset({CARRY_ON}),
        )
        return None if response.status_code == CARRY_ON else _id(response.json())

    def look(self, video: str) -> Seen:
        found = self._read("videos", part="snippet,status", id=video)
        if not found or found[0]["status"].get("uploadStatus") == "deleted":
            return Seen(BufferState.GONE)
        status = found[0]["status"]
        if status.get("uploadStatus") in ("failed", "rejected"):
            why = status.get("failureReason") or status.get("rejectionReason") or "no reason"
            return Seen(BufferState.FAILED, problem=f"YouTube: {why}")
        if status.get("privacyStatus") == Visibility.PRIVATE:
            return Seen(BufferState.WAITING)
        return Seen(BufferState.PUBLISHED, address_of(video), _published(found[0]))

    def results(self, videos: Sequence[str]) -> list[Result]:
        """0 is really 0 here. A number that YouTube hides is left out."""
        found: list[dict[str, Any]] = []
        for some in batched(videos, MOST_IDS):
            found += self._read("videos", part="snippet,status,statistics", id=",".join(some))
        return [
            Result(
                id=item["id"],
                url=address_of(item["id"]),
                text=item["snippet"]["title"],
                channel=item["snippet"]["channelId"],
                published=_published(item),
                numbers={
                    ours: float(item["statistics"][theirs])
                    for theirs, ours in NUMBERS.items()
                    if theirs in item.get("statistics", {})
                },
                updated=None,
            )
            for item in found
            if item["status"].get("privacyStatus") != Visibility.PRIVATE
        ]


def address_of(video: str) -> str:
    return f"https://www.youtube.com/shorts/{video}"


def _published(item: dict[str, Any]) -> datetime:
    return datetime.fromisoformat(item["snippet"]["publishedAt"])


def _id(answer: Any) -> str:
    if not isinstance(answer, dict) or not answer.get("id"):
        raise ServiceError("YouTube", "gave no ID for the video")
    return str(answer["id"])


def about_video(public: Public) -> dict[str, Any]:
    """What was approved, in YouTube's words. A draft is private, and the owner opens it there."""
    privacy = Visibility.PRIVATE if public.send is Send.DRAFT else public.visibility
    status: dict[str, Any] = {
        "privacyStatus": privacy.value,
        "selfDeclaredMadeForKids": False,
        "containsSyntheticMedia": public.made_with_ai,
    }
    if public.when:
        if privacy is not Visibility.PUBLIC:
            raise OwnerError("YouTube takes a time only for a video that becomes public")
        status |= {"privacyStatus": "private", "publishAt": public.when.isoformat()}
    return {
        "snippet": {
            "title": public.title,
            "description": public.text,
            "tags": list(dict.fromkeys(HASHTAG.findall(public.text))),
            "categoryId": SCIENCE_AND_TECHNOLOGY,
        },
        "status": status,
    }
