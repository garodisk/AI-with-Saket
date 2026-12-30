"""What the owner picks in Google Photos, through Google's own Picker.

The program can see the files that were picked, and nothing else in the library. It has no way to
change or delete anything there: the permission only reads, and only what was picked.
"""

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from pathlib import Path
from typing import Any, Protocol
from urllib.parse import urlsplit

from saket_os.errors import OwnerError, ServiceError
from saket_os.evidence import Record
from saket_os.google.drive import SignedIn
from saket_os.http import Http

HOST = "https://photospicker.googleapis.com/v1"
FILE_HOST = ".googleusercontent.com"
MOST_AT_ONCE = 2000  # Google's own limit
GONE = {400, 404, 410}  # Google doesn't say which one an ended session gives


class PickKind(StrEnum):
    PHOTO = "photo"
    VIDEO = "video"


class Readiness(StrEnum):
    READY = "ready"
    PROCESSING = "processing"  # Google is still preparing the video
    FAILED = "failed"


class Picking(Record):
    """One time that the owner is asked to choose. The link works until it ends."""

    id: str
    link: str
    until: datetime
    most: int
    chosen: bool = False
    look_again_seconds: float = 5
    patience_seconds: float = 1800


@dataclass(frozen=True)
class Picked:
    id: str
    name: str
    kind: PickKind
    taken: datetime
    width: int
    height: int
    readiness: Readiness
    address: str = field(repr=False)  # opens the file for an hour, for whoever is signed in


class EndedError(OwnerError):
    """The link is too old, or was closed."""

    def __init__(self) -> None:
        super().__init__("That Google Photos link has ended. Run `saket photos pick` again")


class PhotoPicker(Protocol):
    def begin(self, most: int) -> Picking: ...
    def look(self, picking: Picking) -> Picking: ...
    def picked(self, picking: Picking) -> list[Picked]: ...
    def fetch(self, picking: Picking, item: Picked, to: Path) -> None: ...
    def end(self, picking: Picking) -> None: ...


@dataclass
class GooglePhotos:
    access: SignedIn
    http: Http

    def begin(self, most: int) -> Picking:
        wanted = {"pickingConfig": {"maxItemCount": str(most)}}
        answer = self._ask("POST", "sessions", json=wanted, repeatable=False)
        return _picking(answer, most)

    def look(self, picking: Picking) -> Picking:
        return _picking(self._ask("GET", f"sessions/{picking.id}", session=True), picking.most)

    def picked(self, picking: Picking) -> list[Picked]:
        found: list[Picked] = []
        page = ""
        while True:
            params = {"sessionId": picking.id, "pageSize": "100"}
            answer = self._ask(
                "GET",
                "mediaItems",
                session=True,
                params=params | ({"pageToken": page} if page else {}),
            )
            found += [_picked(item) for item in answer.get("mediaItems", [])]
            page = answer.get("nextPageToken", "")
            if not page:
                return found

    def fetch(self, picking: Picking, item: Picked, to: Path) -> None:
        try:
            self._download(item, to)
        except ServiceError as error:
            if error.status not in {401, 403, 404, 410}:
                raise
            # The address lasts an hour, which a few long videos can use up. Ask for a new one.
            again = [one for one in self.picked(picking) if one.id == item.id]
            if not again:
                raise
            self._download(again[0], to)

    def end(self, picking: Picking) -> None:
        """Closes the choosing. Nothing in the library changes."""
        self.http.send(
            "DELETE",
            f"{HOST}/sessions/{picking.id}",
            headers=self.access.headers(),
            accept=frozenset(GONE),
        )

    def _download(self, item: Picked, to: Path) -> None:
        if not _is_googles(item.address):
            raise ServiceError("Google Photos", "gave an address that isn't Google's")
        # "=d" is the photo as it was taken, without its place. "=dv" is Google's copy of a video.
        ending = "=dv" if item.kind is PickKind.VIDEO else "=d"
        self.http.download(
            item.address + ending, to, onward=_is_googles, headers=self.access.headers()
        )

    def _ask(self, method: str, path: str, session: bool = False, **options: Any) -> dict[str, Any]:
        headers = self.access.headers()
        try:
            return self.http.json(method, f"{HOST}/{path}", headers=headers, **options)
        except ServiceError as error:
            if session and error.status in GONE:
                raise EndedError from None
            if error.status == 403:
                raise OwnerError(
                    "Google Photos refused. Turn on the Google Photos Picker API and sign in with "
                    "`saket google sign-in --photos`. docs/SETUP.md has the steps"
                ) from None
            raise


def _is_googles(address: str) -> bool:
    """Our sign-in goes along, so it must be a place where only Google keeps files."""
    place = urlsplit(address)
    return place.scheme == "https" and (place.hostname or "").endswith(FILE_HOST)


def _seconds(text: Any, otherwise: float) -> float:
    """Google writes a length of time as "5s" or "1.5s"."""
    try:
        return float(str(text).removesuffix("s"))
    except ValueError:
        return otherwise


def _picking(answer: dict[str, Any], most: int) -> Picking:
    polling = answer.get("pollingConfig", {})
    ends = answer.get("expireTime")
    return Picking(
        id=answer["id"],
        link=answer["pickerUri"],
        until=datetime.fromisoformat(ends) if ends else datetime.now(UTC) + timedelta(hours=1),
        most=most,
        chosen=bool(answer.get("mediaItemsSet", False)),
        look_again_seconds=_seconds(polling.get("pollInterval"), 5),
        patience_seconds=_seconds(polling.get("timeoutIn"), 1800),
    )


def _picked(item: dict[str, Any]) -> Picked:
    file = item["mediaFile"]
    about = file.get("mediaFileMetadata", {})
    video = item.get("type") == "VIDEO"
    state = about.get("videoMetadata", {}).get("processingStatus", "READY")
    waiting = {"PROCESSING": Readiness.PROCESSING, "FAILED": Readiness.FAILED}
    return Picked(
        id=item["id"],
        name=file.get("filename") or f"google-photos-{item['id'][:8]}{'.mp4' if video else '.jpg'}",
        kind=PickKind.VIDEO if video else PickKind.PHOTO,
        taken=datetime.fromisoformat(item["createTime"]),
        width=int(about.get("width", 0)),
        height=int(about.get("height", 0)),
        readiness=waiting.get(state, Readiness.READY) if video else Readiness.READY,
        address=file["baseUrl"],
    )
