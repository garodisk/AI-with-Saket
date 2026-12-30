"""Log lines that anyone may read. GitHub shows this repo's logs to strangers."""

import os
import re
import sys
import traceback
from collections.abc import Generator
from contextlib import contextmanager
from datetime import date
from decimal import Decimal
from enum import Enum, StrEnum
from pathlib import Path

from saket_os.errors import OwnerError

PACKAGE = Path(__file__).parent


class PublicId(str):
    """A name the program made itself, such as linkedin-2. Anything like a sentence is refused."""

    def __new__(cls, value: str) -> "PublicId":
        if not re.fullmatch(r"[a-z0-9][a-z0-9./-]{0,60}", value):
            raise ValueError("this isn't a name the program made")
        return super().__new__(cls, value)


class OwnersName(PublicId):
    """A name the owner may have chosen, such as a video project's. The public log hides it."""


# Free text is missing on purpose: it could be a source's words, a draft or a key.
SafeValue = int | float | Decimal | date | Enum | PublicId


class Event(StrEnum):
    EDITION = "edition"
    JOB = "job"
    COLLECTION = "collection"
    CREDENTIAL = "credential"
    GOOGLE = "google"
    DRAFT = "draft"
    INBOX = "inbox"
    PHOTOS = "photos"
    VIDEO = "video"
    PUBLISH = "publish"
    ANALYTICS = "analytics"
    SPENDING = "spending"
    X = "x"
    REPORTS = "reports"
    PREFERENCE = "preference"
    VISUAL = "visual"
    NEWSLETTER = "newsletter"
    CLOUD = "cloud"
    FEEDBACK = "feedback"
    BACKUP = "backup"


def log(event: Event, **fields: SafeValue) -> None:
    for name, value in fields.items():
        if not isinstance(value, SafeValue):
            raise TypeError(f"{name} is a {type(value).__name__}, which isn't safe to log")
    whole = [f"{name}={_shown(value)}" for name, value in fields.items()]
    public = [
        f"{name}=hidden" if isinstance(value, OwnersName) else said
        for said, (name, value) in zip(whole, fields.items(), strict=True)
    ]
    anyone_reads = _kept is not None or os.environ.get("GITHUB_ACTIONS") == "true"
    print(" ".join([event.value, *(public if anyone_reads else whole)]))
    if _kept is not None:
        _kept.append(" ".join([event.value, *whole]))


def _shown(value: SafeValue) -> str:
    return str(value.value if isinstance(value, Enum) else value)


_kept: list[str] | None = None


@contextmanager
def kept_private() -> Generator[list[str]]:
    """Keeps private text for an email to the owner, where printing it would show it to anyone."""
    global _kept
    _kept = said = []
    try:
        yield said
    finally:
        _kept = None


def log_error(error: BaseException) -> None:
    if isinstance(error, OwnerError):
        if _kept is None:
            print(f"error: {error}", file=sys.stderr)
            return
        # Some reasons quote a title, a name on a chart or a file. Those are for the owner only.
        _kept.append(f"It failed: {error}")
        print("error: the reason is in the email", file=sys.stderr)
        return
    frames = traceback.extract_tb(error.__traceback__)
    ours = [frame for frame in frames if Path(frame.filename).is_relative_to(PACKAGE)]
    place = f" at {Path(ours[-1].filename).name}:{ours[-1].lineno}" if ours else ""
    print(f"error: {type(error).__name__}{place}. The message is hidden", file=sys.stderr)


def show_private(text: str) -> None:
    """Prints private text for the owner at their own computer, and nowhere else."""
    if _kept is not None:
        _kept.append(text)
        return
    if os.environ.get("GITHUB_ACTIONS") == "true":
        raise OwnerError("This shows private text, so it doesn't run on GitHub")
    print(text)
