"""Where the owner's things arrive: a folder on this computer, or one in Google Drive."""

import hashlib
import re
import shutil
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from pathlib import Path
from typing import Protocol

from saket_os.errors import OwnerError, ServiceError
from saket_os.evidence import Record
from saket_os.google.drive import FILES, quoted
from saket_os.http import Http
from saket_os.research.instagram import FILE_NAME

NOTES = {".txt", ".md", ".url", ".webloc"}
SOUNDS = {".m4a", ".mp3", ".wav", ".aac", ".ogg", ".oga", ".opus", ".flac", ".caf", ".aiff"}
CLIPS = {".mov", ".mp4", ".m4v", ".webm", ".mkv", ".3gp"}
UNFINISHED = re.compile(r"^[.~]|\.(tmp|part|partial|crdownload|download|icloud)$", re.IGNORECASE)
GOOGLE_DOC = "application/vnd.google-apps.document"
TEXTS = {"text/plain", "text/markdown", "text/x-markdown"}
GOOGLE_FOLDER = "application/vnd.google-apps.folder"


class Kind(StrEnum):
    NOTE = "note"  # or links. Its text decides which
    VOICE = "voice"
    CLIP = "clip"
    CREATORS = "creators"  # what another tool found on Instagram, for the next edition
    UNSUPPORTED = "unsupported"


class Item(Record):
    place: str  # its path or its Drive ID
    name: str  # private: the owner chose it
    kind: Kind
    size: int
    changed: datetime
    fingerprint: str  # the same for the same content, whatever its name
    exported: bool = False  # a Google Doc, which has to be turned into text
    mime: str = ""  # what Drive says it is


class SignedIn(Protocol):
    def headers(self) -> dict[str, str]: ...


class Inbox(Protocol):
    def items(self) -> list[Item]: ...
    def fetch(self, item: Item, to: Path) -> None: ...


def kind_of(name: str) -> Kind:
    suffix = Path(name).suffix.lower()
    if FILE_NAME.fullmatch(name) and suffix in {".md", ".txt", ".json"}:
        return Kind.CREATORS
    if suffix in NOTES:
        return Kind.NOTE
    if suffix in SOUNDS:
        return Kind.VOICE
    return Kind.CLIP if suffix in CLIPS else Kind.UNSUPPORTED


def has_arrived(item: Item, now: datetime, settle: timedelta) -> bool:
    return (
        not UNFINISHED.search(item.name)
        and (item.size > 0 or item.exported)
        and now - item.changed >= settle
    )


def file_checksum(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


@dataclass(frozen=True)
class LocalInbox:
    root: Path

    def items(self) -> list[Item]:
        if not self.root.is_dir():
            return []
        found = []
        for path in sorted(self.root.iterdir()):
            if path.is_symlink() or not path.is_file():
                continue
            about = path.stat()
            found.append(
                Item(
                    place=str(path),
                    name=path.name,
                    kind=kind_of(path.name),
                    size=about.st_size,
                    changed=datetime.fromtimestamp(about.st_mtime, UTC),
                    fingerprint=file_checksum(path),
                )
            )
        return found

    def fetch(self, item: Item, to: Path) -> None:
        shutil.copyfile(item.place, to)


@dataclass(frozen=True)
class DriveInbox:
    access: SignedIn
    http: Http
    folder: str

    def items(self) -> list[Item]:
        self._check_folder()
        found = []
        page = ""
        while True:
            answer = self.http.json(
                "GET",
                FILES,
                headers=self.access.headers(),
                params={
                    "q": f"{quoted(self.folder)} in parents and trashed = false",
                    "fields": "nextPageToken, "
                    "files(id, name, mimeType, size, modifiedTime, md5Checksum)",
                    "orderBy": "createdTime",
                    "pageSize": "1000",
                    **({"pageToken": page} if page else {}),
                },
            )
            found += [self._item(file) for file in answer.get("files", [])]
            page = answer.get("nextPageToken", "")
            if not page:
                return [item for item in found if item is not None]

    def fetch(self, item: Item, to: Path) -> None:
        if item.exported:
            # A report's links may be behind other words, and plain text would lose them.
            shape = "text/markdown" if item.kind is Kind.CREATORS else "text/plain"
            url, params = f"{FILES}/{item.place}/export", {"mimeType": shape}
        else:
            url, params = f"{FILES}/{item.place}", {"alt": "media"}
        self.http.download(url, to, headers=self.access.headers(), params=params)

    def _check_folder(self) -> None:
        """A folder the app may not see gives an empty list, not an error, so ask for it."""
        url = f"{FILES}/{self.folder}"
        try:
            self.http.send(
                "GET", url, headers=self.access.headers(), params={"fields": "id, mimeType"}
            )
        except ServiceError as error:
            if error.status != 404:
                raise
            raise OwnerError(
                "The folder in Drive can't be seen. Check its ID, and see docs/SETUP.md about "
                "the permission it needs"
            ) from None

    @staticmethod
    def _item(file: Mapping[str, str]) -> Item | None:
        if file["mimeType"] == GOOGLE_FOLDER:
            return None
        document = file["mimeType"] == GOOGLE_DOC
        name = file["name"]
        # What Drive says counts, not only the name: a tool may leave out the ending.
        if document or (file["mimeType"] in TEXTS and kind_of(name) is Kind.UNSUPPORTED):
            name += ".txt"
        return Item(
            place=file["id"],
            name=file["name"],
            kind=kind_of(name),
            size=int(file.get("size", 0)),
            changed=datetime.fromisoformat(file["modifiedTime"]),
            # A Google Doc has no checksum. This names one state of it, until its text is read.
            fingerprint=file.get("md5Checksum") or f"{file['id']} {file['modifiedTime']}",
            exported=document,
            mime=file["mimeType"],
        )


@dataclass(frozen=True)
class Typed:
    """One link or thought that the owner gave at the keyboard, as if a phone had sent it."""

    text: str
    now: datetime

    def items(self) -> list[Item]:
        content = self.text.encode()
        return [
            Item(
                place="typed",
                name="typed.txt",
                kind=Kind.NOTE,
                size=len(content),
                changed=self.now - timedelta(days=1),  # it has arrived in full
                fingerprint=hashlib.sha256(content).hexdigest(),
            )
        ]

    def fetch(self, item: Item, to: Path) -> None:
        to.write_text(self.text)


MADE_UP = {
    "idea.txt": "I think most people pay for the wrong plan. I tried Lantern 2 on my own "
    "bills last week and it missed two of them. Lantern 2 costs 4 dollars.",
    "read later.txt": "https://example.com/made-up/phone-link\n",
    "walk.m4a": "made-up sound",
    "demo.mov": "made-up picture",
    "photo.heic": "made-up photo",
    "arriving.txt": "half of a no",
}


@dataclass(frozen=True)
class MadeUpInbox:
    """One of each kind, and a file that is still arriving."""

    now: Callable[[], datetime]

    def items(self) -> list[Item]:
        return [
            Item(
                place=name,
                name=name,
                kind=kind_of(name),
                size=len(text),
                changed=self.now() - timedelta(minutes=0 if name == "arriving.txt" else 60),
                fingerprint=hashlib.sha256(text.encode()).hexdigest(),
            )
            for name, text in MADE_UP.items()
        ]

    def fetch(self, item: Item, to: Path) -> None:
        to.write_text(MADE_UP[item.place])
