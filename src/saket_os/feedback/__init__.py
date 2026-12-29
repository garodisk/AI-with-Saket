"""What the owner said about each piece and version. Private, and never a lasting rule by itself.

A change they ask for is about that piece only. What should always hold is a preference.
"""

from datetime import datetime
from enum import StrEnum

from pydantic import Field

from saket_os.evidence import Record
from saket_os.store import Store, load, save

PATH = "feedback.json"


class Verdict(StrEnum):
    CHANGE = "change"  # what they asked to be different
    LIKED = "liked"
    DISLIKED = "disliked"


class Said(Record):
    at: datetime
    batch: str = ""  # empty for a video
    piece: str
    version: int  # the one they were looking at
    verdict: Verdict
    words: str
    file: str = ""  # the text of a draft they liked, as an example for later ones


class Feedback(Record):
    said: list[Said] = Field(default_factory=list)


def load_feedback(store: Store) -> Feedback:
    return load(store, PATH, Feedback) or Feedback()


def note(store: Store, said: Said) -> None:
    kept = load_feedback(store)
    kept.said.append(said)
    save(store, PATH, kept)


def asked_for(store: Store, at: datetime, batch: str, piece: str, version: int, words: str) -> None:
    """Called once the new version is there, with the one they were looking at."""
    said = Said(
        at=at, batch=batch, piece=piece, version=version, verdict=Verdict.CHANGE, words=words
    )
    note(store, said)
