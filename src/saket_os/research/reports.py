"""Brings in the weekly reports that other tools, such as Muse and Grok, save in a folder.

A report is never required: whatever goes wrong here is a gap, and the edition goes on.
"""

import tempfile
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path

from saket_os.editions import NEW_YORK
from saket_os.errors import OwnerError
from saket_os.inbox.folder import Inbox, Item, Kind, has_arrived
from saket_os.inbox.settings import InboxSettings
from saket_os.research.collect import Gap, GapReason
from saket_os.research.outside import (
    EVERY,
    KEPT_DAYS,
    About,
    about_what,
    day_in,
    is_practice,
    save_export,
)
from saket_os.store import Store


@dataclass(frozen=True)
class Brought:
    new: int
    gaps: dict[str, Gap] = field(default_factory=dict)  # by the report's label


def day_of(item: Item) -> date:
    """The day in the file's name. Without one, the day it was last changed."""
    return day_in(item.name) or item.changed.astimezone(NEW_YORK).date()


def wanted(items: Sequence[Item], now: datetime, settings: InboxSettings) -> list[Item]:
    """Finished, recent reports. A file with `test` in its name is only for trying things out."""
    oldest = now.astimezone(NEW_YORK).date() - timedelta(days=KEPT_DAYS)
    settle = timedelta(minutes=settings.settle_minutes)
    return [
        item
        for item in items
        if item.kind is Kind.REPORT
        and not is_practice(item.name)
        and day_of(item) > oldest
        and has_arrived(item, now, settle)
    ]


def bring_in(
    open_reports: Callable[[], Inbox | None], store: Store, settings: InboxSettings, now: datetime
) -> Brought:
    """Saves the reports that we don't have yet. The same words are saved once."""
    try:
        folder = open_reports()
        if folder is None:
            return Brought(0)
        items = wanted(folder.items(), now, settings)
    except OwnerError:
        failed = GapReason.PROVIDER_FAILED
        return Brought(0, {one.label: Gap(source=one.label, reason=failed) for one in EVERY})
    new, gaps = 0, {}
    for item in items:
        about = subject(item.name)
        try:
            words = words_of(folder, item, settings)
            new += save_export(store, about, item.name, words, day_of(item), now)
        except OwnerError:
            gaps[about.label] = Gap(source=about.label, reason=GapReason.UNREADABLE)
    return Brought(new, gaps)


def subject(name: str) -> About:
    about = about_what(name)
    if about is None:
        raise OwnerError(
            "The file's name doesn't say what it is about. Call it x-research-2026-12-28.md or "
            "instagram-research-2026-12-28.md"
        )
    return about


def words_of(folder: Inbox, item: Item, settings: InboxSettings) -> str:
    with tempfile.TemporaryDirectory() as place:
        file = Path(place) / "report"
        folder.fetch(item, file)
        return words_in(file, settings)


def words_in(file: Path, settings: InboxSettings) -> str:
    try:
        text = file.read_text("utf-8-sig").strip()
    except UnicodeDecodeError:
        raise OwnerError("The report isn't plain text") from None
    if not text:
        raise OwnerError("The report has no words in it")
    if len(text) > settings.max_export_characters:
        raise OwnerError("The report is longer than config/inbox.toml allows")
    return text
