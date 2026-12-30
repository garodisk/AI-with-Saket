"""Where the owner's things arrive: a folder on this computer, or one in Google Drive."""

import hashlib
import re
import shutil
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from functools import partial
from pathlib import Path
from typing import Any, Protocol

from saket_os.errors import OwnerError, ServiceError
from saket_os.evidence import Record
from saket_os.google.drive import ALREADY_CREATED, FILES, FOLDER_TYPE, SignedIn, quoted, send_file
from saket_os.http import Http
from saket_os.research.outside import about_what

NOTES = {".txt", ".md", ".url", ".webloc"}
SOUNDS = {".m4a", ".mp3", ".wav", ".aac", ".ogg", ".oga", ".opus", ".flac", ".caf", ".aiff"}
CLIPS = {".mov", ".mp4", ".m4v", ".webm", ".mkv", ".3gp"}
PICTURES = {".jpg", ".jpeg", ".png", ".webp", ".heic", ".heif"}
UNFINISHED = re.compile(r"^[.~]|\.(tmp|part|partial|crdownload|download|icloud)$", re.IGNORECASE)
GOOGLE_DOC = "application/vnd.google-apps.document"
TEXTS = {"text/plain", "text/markdown", "text/x-markdown"}
ABOUT_A_FILE = (
    "id, name, mimeType, size, modifiedTime, md5Checksum, "
    "videoMediaMetadata(width, height, durationMillis), imageMediaMetadata(width, height)"
)


class Kind(StrEnum):
    NOTE = "note"  # or links. Its text decides which
    VOICE = "voice"
    CLIP = "clip"
    PICTURE = "picture"
    REPORT = "report"  # what another tool found on Instagram or X, for the next edition
    UNSUPPORTED = "unsupported"


# Folders inside the inbox, so that the owner can find things. Anything also works outside them.
SHELVES = {
    Kind.CLIP: "videos",
    Kind.PICTURE: "pictures",
    Kind.VOICE: "voice",
    Kind.NOTE: "ideas",
}


BY_MEDIA = {"video": Kind.CLIP, "image": Kind.PICTURE, "audio": Kind.VOICE}


class Item(Record):
    place: str  # its path or its Drive ID
    name: str  # private: the owner chose it
    kind: Kind
    size: int
    changed: datetime
    fingerprint: str  # the same for the same content, whatever its name
    exported: bool = False  # a Google Doc, which has to be turned into text
    mime: str = ""  # what Drive says it is
    seconds: float = 0  # of a clip, if it is known without opening it
    width: int = 0
    height: int = 0
    taken: datetime | None = None  # when it was recorded, if that is known


class Inbox(Protocol):
    def items(self) -> list[Item]: ...
    def fetch(self, item: Item, to: Path) -> None: ...
    def fingerprint(self, file: Path) -> str:
        """What an item with this content has as its fingerprint."""
        ...

    def add(self, file: Path, name: str) -> Item:
        """Copies a file into the folder for its kind. What is there already stays as it is."""
        ...


def kind_of(name: str) -> Kind:
    suffix = Path(name).suffix.lower()
    if about_what(name) and suffix in {".md", ".txt", ".json"}:
        return Kind.REPORT
    if suffix in NOTES:
        return Kind.NOTE
    if suffix in SOUNDS:
        return Kind.VOICE
    if suffix in PICTURES:
        return Kind.PICTURE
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
        places = [self.root, *(self.root / shelf for shelf in SHELVES.values())]
        return [
            self.about(path)
            for place in places
            if place.is_dir() and not place.is_symlink()
            for path in sorted(place.iterdir())
            if path.is_file() and not path.is_symlink()
        ]

    @staticmethod
    def about(path: Path) -> Item:
        about = path.stat()
        return Item(
            place=str(path),
            name=path.name,
            kind=kind_of(path.name),
            size=about.st_size,
            changed=datetime.fromtimestamp(about.st_mtime, UTC),
            fingerprint=file_checksum(path),
        )

    def fetch(self, item: Item, to: Path) -> None:
        shutil.copyfile(item.place, to)

    def fingerprint(self, file: Path) -> str:
        return file_checksum(file)

    def add(self, file: Path, name: str) -> Item:
        shelf = self.root / SHELVES.get(kind_of(name), "")
        shelf.mkdir(parents=True, exist_ok=True)
        plain = Path(name.replace("/", "-").lstrip(".~") or "unnamed")
        place, number = shelf / plain, 1
        while place.exists():
            number += 1
            place = shelf / f"{plain.stem} ({number}){plain.suffix}"
        unfinished = place.with_name(f"{place.name}.part")
        shutil.copyfile(file, unfinished)
        unfinished.replace(place)
        return self.about(place)


@dataclass(frozen=True)
class DriveInbox:
    access: SignedIn
    http: Http
    folder: str
    shelves: bool = False  # also looks in its own folders for videos, pictures, voice and ideas
    writer: SignedIn | None = None  # puts files in, if the one that reads may not

    def items(self) -> list[Item]:
        self._check_folder()
        found = self._files_in(self.folder)
        inside = [file for file in found if file["mimeType"] == FOLDER_TYPE]
        for file in inside if self.shelves else []:
            if file["name"] in SHELVES.values():
                found += self._files_in(file["id"])
        return [self._item(file) for file in found if file["mimeType"] != FOLDER_TYPE]

    def _files_in(self, folder: str, access: SignedIn | None = None) -> list[dict[str, Any]]:
        found: list[dict[str, Any]] = []
        page = ""
        while True:
            answer = self.http.json(
                "GET",
                FILES,
                headers=(access or self.access).headers(),
                params={
                    "q": f"{quoted(folder)} in parents and trashed = false",
                    "fields": f"nextPageToken, files({ABOUT_A_FILE})",
                    "orderBy": "createdTime",
                    "pageSize": "1000",
                    **({"pageToken": page} if page else {}),
                },
            )
            found += answer.get("files", [])
            page = answer.get("nextPageToken", "")
            if not page:
                return found

    def fetch(self, item: Item, to: Path) -> None:
        if item.exported:
            # A report's links may be behind other words, and plain text would lose them.
            shape = "text/markdown" if item.kind is Kind.REPORT else "text/plain"
            url, params = f"{FILES}/{item.place}/export", {"mimeType": shape}
        else:
            url, params = f"{FILES}/{item.place}", {"alt": "media"}
        self.http.download(url, to, headers=self.access.headers(), params=params)

    def fingerprint(self, file: Path) -> str:
        """Drive names a file's content by its MD5. It only tells copies apart here."""
        with file.open("rb") as content:
            return hashlib.file_digest(
                content, partial(hashlib.md5, usedforsecurity=False)
            ).hexdigest()

    def shelf(self, name: str) -> str:
        """The ID of one of the folders inside the inbox. Makes it if it isn't there."""
        writer = self.writer or self.access
        for file in self._files_in(self.folder, writer):
            if file["name"] == name and file["mimeType"] == FOLDER_TYPE:
                return str(file["id"])
        ids = self.http.json(
            "GET",
            f"{FILES}/generateIds",
            headers=writer.headers(),
            params={"count": "1", "space": "drive"},
        )
        about = {"name": name, "mimeType": FOLDER_TYPE, "parents": [self.folder]}
        new = str(ids["ids"][0])
        self.http.send(
            "POST",
            FILES,
            headers=writer.headers(),
            json=about | {"id": new},
            accept=frozenset({ALREADY_CREATED}),
        )
        return new

    def add(self, file: Path, name: str) -> Item:
        shelf = SHELVES.get(kind_of(name))
        parent = self.shelf(shelf) if shelf else self.folder
        about = {"name": name, "parents": [parent]}
        writer = self.writer or self.access
        sent = send_file(writer, self.http, file, about, fields=ABOUT_A_FILE)
        # Drive may still be reading a long video, so what it hasn't said yet is worked out here.
        return self._item(
            {"md5Checksum": self.fingerprint(file), "size": file.stat().st_size} | sent
        )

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
    def _item(file: Mapping[str, Any]) -> Item:
        document = file["mimeType"] == GOOGLE_DOC
        name = file["name"]
        # What Drive says counts, not only the name: a tool may leave out the ending.
        if document or (file["mimeType"] in TEXTS and kind_of(name) is Kind.UNSUPPORTED):
            name += ".txt"
        kind = kind_of(name)
        if kind is Kind.UNSUPPORTED:
            kind = BY_MEDIA.get(file["mimeType"].split("/")[0], kind)
        shape = file.get("videoMediaMetadata") or file.get("imageMediaMetadata") or {}
        return Item(
            place=file["id"],
            name=file["name"],
            kind=kind,
            size=int(file.get("size", 0)),
            changed=datetime.fromisoformat(file["modifiedTime"]),
            # A Google Doc has no checksum. This names one state of it, until its text is read.
            fingerprint=file.get("md5Checksum") or f"{file['id']} {file['modifiedTime']}",
            exported=document,
            mime=file["mimeType"],
            seconds=int(shape.get("durationMillis", 0)) / 1000,
            width=int(shape.get("width", 0)),
            height=int(shape.get("height", 0)),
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

    def fingerprint(self, file: Path) -> str:
        return file_checksum(file)

    def add(self, file: Path, name: str) -> Item:
        raise OwnerError("Nothing can be put here")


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

    def fingerprint(self, file: Path) -> str:
        return file_checksum(file)

    def add(self, file: Path, name: str) -> Item:
        """An offline run keeps nothing, so this only says what it would have been."""
        return LocalInbox.about(file).model_copy(update={"name": name, "kind": kind_of(name)})
