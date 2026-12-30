"""Where private files live: a git-ignored folder on this computer, or Google Drive.

Paths look the same in both, such as editions/2026-12-28/research.md.
"""

import hashlib
import os
import re
import shutil
from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from typing import Protocol

from pydantic import BaseModel, ValidationError

from saket_os.errors import DamagedError

SAFE_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")


class Store(Protocol):
    def read(self, path: str) -> bytes | None: ...
    def write(self, path: str, content: bytes) -> None: ...
    def write_file(self, path: str, file: Path) -> None:
        """The same as write, for a file too large to hold in memory."""
        ...

    def fetch_file(self, path: str, to: Path) -> bool:
        """Copies a stored file to this computer. False if it isn't there."""
        ...

    def names(self, folder: str) -> list[str]:
        """The files and folders directly inside a folder, sorted. Empty if it doesn't exist."""
        ...

    def link(self, folder: str) -> str:
        """Where the owner can open a folder."""
        ...


def path_parts(path: str) -> list[str]:
    parts = path.split("/")
    if not all(SAFE_NAME.fullmatch(part) for part in parts):
        raise ValueError("a stored path has an unsafe name")
    return parts


@dataclass(frozen=True)
class LocalStore:
    root: Path

    def read(self, path: str) -> bytes | None:
        try:
            return self._place(path).read_bytes()
        except FileNotFoundError:
            return None

    def write(self, path: str, content: bytes) -> None:
        place = self._place(path)
        place.parent.mkdir(parents=True, exist_ok=True)
        unfinished = place.with_name(f".{place.name}.unfinished")
        unfinished.write_bytes(content)
        os.replace(unfinished, place)

    def write_file(self, path: str, file: Path) -> None:
        place = self._place(path)
        place.parent.mkdir(parents=True, exist_ok=True)
        unfinished = place.with_name(f".{place.name}.unfinished")
        shutil.copyfile(file, unfinished)
        unfinished.replace(place)

    def fetch_file(self, path: str, to: Path) -> bool:
        place = self._place(path)
        if not place.is_file():
            return False
        shutil.copyfile(place, to)
        return True

    def names(self, folder: str) -> list[str]:
        place = self._place(folder)
        if not place.is_dir():
            return []
        return sorted(item.name for item in place.iterdir() if not item.name.startswith("."))

    def link(self, folder: str) -> str:
        return str(self._place(folder).resolve())

    def _place(self, path: str) -> Path:
        return self.root.joinpath(*path_parts(path))


@dataclass(frozen=True)
class ReadOnce:
    """For a look at many things that rest on the same few files. In Drive each read takes time.

    What is written goes straight on, and is read again.
    """

    store: Store
    _files: dict[str, bytes | None] = field(default_factory=dict)
    _names: dict[str, list[str]] = field(default_factory=dict)

    def read(self, path: str) -> bytes | None:
        if path not in self._files:
            self._files[path] = self.store.read(path)
        return self._files[path]

    def write(self, path: str, content: bytes) -> None:
        self._forget()
        self.store.write(path, content)

    def write_file(self, path: str, file: Path) -> None:
        self._forget()
        self.store.write_file(path, file)

    def fetch_file(self, path: str, to: Path) -> bool:
        return self.store.fetch_file(path, to)

    def names(self, folder: str) -> list[str]:
        if folder not in self._names:
            self._names[folder] = self.store.names(folder)
        return self._names[folder]

    def link(self, folder: str) -> str:
        return self.store.link(folder)

    def _forget(self) -> None:
        self._files.clear()
        self._names.clear()


def checksum(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def load[Model: BaseModel](store: Store, path: str, model: type[Model]) -> Model | None:
    content = store.read(path)
    try:
        return None if content is None else model.model_validate_json(content)
    except ValidationError:  # its message would repeat what is in the file
        raise DamagedError(f"{path} is damaged or from a newer version") from None


def save(store: Store, path: str, value: BaseModel) -> None:
    store.write(path, value.model_dump_json(indent=2).encode())


class Delivered(StrEnum):
    WRITTEN = "written"
    UNCHANGED = "unchanged"
    KEPT_EDIT = "kept_edit"


def deliver(
    store: Store, path: str, content: bytes, receipts: Mapping[str, str], name: str
) -> Delivered:
    """Writes a file, unless the owner has changed the copy we wrote before."""
    present = store.read(path)
    if present is None:
        store.write(path, content)
        return Delivered.WRITTEN
    if present == content:
        return Delivered.UNCHANGED
    if receipts.get(name) != checksum(present):
        return Delivered.KEPT_EDIT
    store.write(path, content)
    return Delivered.WRITTEN
