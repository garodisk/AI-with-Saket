"""The carousel ideas of a batch: the edition's own, or a list made for it later.

A finished edition never changes. So a new list, or the first one for an edition from before there
were any, lies with the batch's visuals and counts instead of the edition's own.
"""

from dataclasses import replace
from datetime import datetime

from saket_os.decisions import accepted_decisions
from saket_os.evidence import Record
from saket_os.preferences import preferences_text
from saket_os.research.answers import CarouselIdeas
from saket_os.research.ledger import batch_material, home, presentation_of
from saket_os.research.settings import load_research_settings
from saket_os.research.writing import (
    CAROUSEL_IDEAS,
    CAROUSEL_IDEAS_DATA,
    Writer,
    carousel_files,
)
from saket_os.settings import Job
from saket_os.store import Store, load, save
from saket_os.visuals.book import FOLDER
from saket_os.visuals.settings import looks_in_words
from saket_os.workspace import Workspace

FOUND = "carousel-ideas-found.json"  # when a later list was made


def places(batch: str) -> list[str]:
    return [f"{FOLDER}/{batch}", home(batch)]


def load_ideas(store: Store, batch: str) -> CarouselIdeas | None:
    for place in places(batch):
        if found := load(store, f"{place}/{CAROUSEL_IDEAS_DATA}", CarouselIdeas):
            return found
    return None


class Found(Record):
    at: datetime


def written(store: Store, batch: str) -> datetime | None:
    """When a list was made later than its edition. None if the edition's own counts."""
    found = load(store, f"{FOLDER}/{batch}/{FOUND}", Found)
    return found.at if found else None


def ideas_as_text(store: Store, batch: str) -> str:
    for place in places(batch):
        if content := store.read(f"{place}/{CAROUSEL_IDEAS}"):
            return content.decode()
    return ""


def find_ideas(workspace: Workspace, batch: str) -> CarouselIdeas:
    """From the claims that the batch already has. Nothing is researched again."""
    store, began = workspace.store, workspace.now()
    material = replace(
        batch_material(store, batch),
        accepted=[decision.text for decision in accepted_decisions(store)],
        preferences=preferences_text(store),
    )
    limits = load_research_settings().writing
    writer = Writer(workspace.provider(Job.WRITE), material, limits)
    found = writer.carousels(looks_in_words(), presentation_of(store, batch))
    for name, text in carousel_files(found, material).items():
        store.write(f"{FOLDER}/{batch}/{name}", text.encode())
    save(store, f"{FOLDER}/{batch}/{FOUND}", Found(at=began))
    return found
