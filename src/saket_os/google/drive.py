"""Google Drive as a store of private files. It sees only what this app created."""

import json
import secrets
from dataclasses import dataclass, field
from typing import Any

from saket_os.google.sign_in import Access
from saket_os.http import Http
from saket_os.store import path_parts

FILES = "https://www.googleapis.com/drive/v3/files"
UPLOADS = "https://www.googleapis.com/upload/drive/v3/files"
FOLDER_TYPE = "application/vnd.google-apps.folder"
ROOT_MARK = {"saketOs": "root"}
MEDIA_TYPES = {
    ".md": "text/markdown",
    ".json": "application/json",
    ".html": "text/html",
    ".pdf": "application/pdf",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".svg": "image/svg+xml",
}
ALREADY_CREATED = 409


def quoted(value: str) -> str:
    return "'" + value.replace("\\", "\\\\").replace("'", "\\'") + "'"


@dataclass
class DriveStore:
    access: Access
    http: Http
    folder_name: str
    _ids: dict[str, str] = field(default_factory=dict)

    # The Store interface

    def read(self, path: str) -> bytes | None:
        found = self._find(path_parts(path))
        if found is None:
            return None
        return self._send("GET", f"{FILES}/{found}", params={"alt": "media"}).content

    def write(self, path: str, content: bytes) -> None:
        parts = path_parts(path)
        found = self._find(parts)
        kind = MEDIA_TYPES.get("." + parts[-1].rsplit(".", 1)[-1], "text/plain")
        if found:
            self._send(
                "PATCH",
                f"{UPLOADS}/{found}",
                params={"uploadType": "media"},
                headers={"Content-Type": kind},
                content=content,
            )
            return
        parent = self._folder(parts[:-1])
        self._ids["/".join(parts)] = self._create(parts[-1], parent, kind, content)

    def names(self, folder: str) -> list[str]:
        found = self._find(path_parts(folder))
        return sorted({item["name"] for item in self._children(found)}) if found else []

    def link(self, folder: str) -> str:
        found = self._find(path_parts(folder))
        return f"https://drive.google.com/drive/folders/{found}" if found else ""

    def folder(self, path: str) -> str:
        """A folder's own ID. Makes the folder if it isn't there."""
        return self._folder(path_parts(path))

    # Finding and making things

    def _find(self, parts: list[str]) -> str | None:
        key = "/".join(parts)
        if key in self._ids:
            return self._ids[key]
        parent = self._root() if len(parts) == 1 else self._find(parts[:-1])
        if parent is None:
            return None
        found = self._search(f"{quoted(parent)} in parents and name = {quoted(parts[-1])}")
        if found:
            self._ids[key] = found[0]["id"]
        return found[0]["id"] if found else None

    def _folder(self, parts: list[str]) -> str:
        if not parts:
            return self._root()
        found = self._find(parts)
        if found is None:
            found = self._create(parts[-1], self._folder(parts[:-1]), FOLDER_TYPE)
            self._ids["/".join(parts)] = found
        return found

    def _root(self) -> str:
        if "" not in self._ids:
            (key, value), *_ = ROOT_MARK.items()
            found = self._search(
                f"appProperties has {{ key={quoted(key)} and value={quoted(value)} }}"
            )
            self._ids[""] = (
                found[0]["id"]
                if found
                else self._create(self.folder_name, None, FOLDER_TYPE, marks=ROOT_MARK)
            )
        return self._ids[""]

    def _children(self, folder: str) -> list[dict[str, Any]]:
        return self._search(f"{quoted(folder)} in parents")

    def _search(self, query: str) -> list[dict[str, Any]]:
        """Oldest first, so that every run picks the same one if there are ever two."""
        items: list[dict[str, Any]] = []
        page = ""
        while True:
            answer = self._send(
                "GET",
                FILES,
                params={
                    "q": f"{query} and trashed = false",
                    "fields": "nextPageToken, files(id, name)",
                    "orderBy": "createdTime",
                    "pageSize": "1000",
                    **({"pageToken": page} if page else {}),
                },
            ).json()
            items += answer.get("files", [])
            page = answer.get("nextPageToken", "")
            if not page:
                return items

    def _create(
        self,
        name: str,
        parent: str | None,
        kind: str,
        content: bytes | None = None,
        marks: dict[str, str] | None = None,
    ) -> str:
        """Asks for the ID first, so that repeating a create can't make a second file."""
        params = {"count": "1", "space": "drive"}
        new = self._send("GET", f"{FILES}/generateIds", params=params).json()["ids"][0]
        about: dict[str, Any] = {"id": new, "name": name, "mimeType": kind}
        if parent:
            about["parents"] = [parent]
        if marks:
            about["appProperties"] = marks
        accept = frozenset({ALREADY_CREATED})
        if content is None:
            self._send("POST", FILES, json=about, accept=accept)
            return new
        edge = secrets.token_hex(16)
        body = (
            f"--{edge}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n"
            f"{json.dumps(about)}\r\n--{edge}\r\nContent-Type: {kind}\r\n\r\n"
        ).encode()
        self._send(
            "POST",
            UPLOADS,
            params={"uploadType": "multipart"},
            headers={"Content-Type": f"multipart/related; boundary={edge}"},
            content=body + content + f"\r\n--{edge}--".encode(),
            accept=accept,
        )
        return new

    def _send(self, method: str, url: str, **options: Any) -> Any:
        headers = {**self.access.headers(), **options.pop("headers", {})}
        return self.http.send(method, url, headers=headers, **options)
