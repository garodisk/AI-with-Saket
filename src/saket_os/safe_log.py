"""Log lines that anyone may read. GitHub shows this repo's logs to strangers."""

import sys
import traceback
from datetime import date
from decimal import Decimal
from enum import Enum, StrEnum
from pathlib import Path

from saket_os.errors import OwnerError

PACKAGE = Path(__file__).parent

# Free text is missing on purpose: it could be a source's words, a draft or a key.
SafeValue = int | float | Decimal | date | Enum


class Event(StrEnum):
    EDITION = "edition"
    JOB = "job"
    COLLECTION = "collection"
    CREDENTIAL = "credential"
    GOOGLE = "google"


def log(event: Event, **fields: SafeValue) -> None:
    for name, value in fields.items():
        if not isinstance(value, SafeValue):
            raise TypeError(f"{name} is a {type(value).__name__}, which isn't safe to log")
    print(" ".join([event.value, *(f"{name}={_shown(value)}" for name, value in fields.items())]))


def _shown(value: SafeValue) -> str:
    return str(value.value if isinstance(value, Enum) else value)


def log_error(error: BaseException) -> None:
    if isinstance(error, OwnerError):
        print(f"error: {error}", file=sys.stderr)
        return
    frames = traceback.extract_tb(error.__traceback__)
    ours = [frame for frame in frames if Path(frame.filename).is_relative_to(PACKAGE)]
    place = f" at {Path(ours[-1].filename).name}:{ours[-1].lineno}" if ours else ""
    print(f"error: {type(error).__name__}{place}. The message is hidden", file=sys.stderr)
