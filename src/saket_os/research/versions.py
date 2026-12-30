"""Which editions exist, which one counts, and how each came to be.

A finished edition is never made again in place. What changes it becomes a new one next to it,
such as 2026-12-28-r2, and `latest.json` says which one of a week the other workflows use.
"""

import re
from collections.abc import Sequence
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from enum import StrEnum

from pydantic import Field

from saket_os.alerts import AlertRecord
from saket_os.costs import charged, usd
from saket_os.editions import NEW_YORK, Edition, edition_for
from saket_os.errors import OwnerError
from saket_os.evidence import Record
from saket_os.research.collect import Gap
from saket_os.research.writing import Coverage
from saket_os.store import checksum, load, save
from saket_os.usage import Line
from saket_os.workspace import Workspace

FOLDER = "editions"
LATEST = f"{FOLDER}/latest.json"
HISTORY = f"{FOLDER}/history.md"
IN_HISTORY = 30
EDITION_NAME = re.compile(r"\d{4}-\d{2}-\d{2}(-r\d+)?")


class Stage(StrEnum):
    STARTED = "started"
    NO_EVIDENCE = "no_evidence"
    DELIVERED = "delivered"


class Component(StrEnum):
    """What can be looked at again without the rest."""

    NEWS = "news"
    FIRST_SOURCES = "first-sources"
    YOUTUBE = "youtube"
    X = "x"
    INSTAGRAM = "instagram"


class UsageLine(Record):
    calls: int
    input_tokens: int
    output_tokens: int
    cost_usd: Decimal


class Late(Record):
    until: datetime
    finished: bool = False
    claims: int = 0


class Manifest(Record):
    edition: str
    mode: str
    since: datetime
    until: datetime
    stage: Stage = Stage.STARTED
    steps: str = "main"  # which saved steps belong to the edition
    started: datetime
    delivered: datetime | None = None
    runs: int = 0
    minutes: float = 0
    headlines: int = 0
    events: int = 0
    sources_read: int = 0
    claims: int = 0
    claims_dropped: int = 0
    coverage: Coverage = Field(default_factory=Coverage)
    gaps: list[Gap] = Field(default_factory=list)
    usage: dict[str, UsageLine] = Field(default_factory=dict)
    files: dict[str, str] = Field(default_factory=dict)  # name and checksum, as delivered
    kept_edits: list[str] = Field(default_factory=list)
    pdf: str = ""  # its name, once it is made. It is made from the files, so it isn't one of them
    alert: AlertRecord | None = None
    failure_alert: AlertRecord | None = None
    late: Late | None = None
    instagram_files: list[str] = Field(default_factory=list)  # the reports that it used
    x_files: list[str] = Field(default_factory=list)
    services: list[Line] = Field(default_factory=list)  # every service that it used
    based_on: str = ""  # the edition that this one renews a part of
    refreshed: list[Component] = Field(default_factory=list)
    rewritten: list[str] = Field(default_factory=list)  # the rest was copied as it was
    edits_left_behind: list[str] = Field(default_factory=list)  # the owner's, in `based_on`
    # Its ideas and event titles have no words from the owner's bookmarks, as since 2026-12-30.
    kept_apart: bool = False
    # Only in editions from before 2026-12-29, when posts could still join a finished one.
    x_added: bool = False
    x_tries: int = 0

    @property
    def week(self) -> str:
        return self.edition[:10]

    @property
    def covered_until(self) -> datetime:
        """Late news without a supported claim is left for the next edition to try again."""
        late = self.late
        return late.until if late and late.finished and late.claims else self.until


class Latest(Record):
    chosen: dict[str, str] = Field(default_factory=dict)  # each week, and the edition that counts


def manifest_path(name: str) -> str:
    return f"{FOLDER}/{name}/manifest.json"


def _order(name: str) -> tuple[str, int]:
    return name[:10], int(name[12:] or 1)


def edition_names(workspace: Workspace) -> list[str]:
    """Oldest first. The tenth revision comes after the second."""
    found = [name for name in workspace.store.names(FOLDER) if EDITION_NAME.fullmatch(name)]
    return sorted(found, key=_order)


def load_manifest(workspace: Workspace, name: str) -> Manifest | None:
    return load(workspace.store, manifest_path(name), Manifest)


def latest_delivered(workspace: Workspace, before: str = "9999") -> Manifest | None:
    """The newest week's edition that counts: the chosen one, or else its newest."""
    names = [name for name in edition_names(workspace) if name[:10] < before]
    chosen = (load(workspace.store, LATEST, Latest) or Latest()).chosen if names else {}
    names.sort(key=lambda name: (name[:10], chosen.get(name[:10]) == name, _order(name)))
    for name in reversed(names):
        manifest = load_manifest(workspace, name)
        if manifest and manifest.stage is Stage.DELIVERED:
            return manifest
    return None


def finished(workspace: Workspace, name: str | None) -> Manifest:
    manifest = load_manifest(workspace, name) if name else latest_delivered(workspace)
    if manifest is None or manifest.stage is not Stage.DELIVERED:
        raise OwnerError("There is no finished edition with that name")
    return manifest


def use(workspace: Workspace, manifest: Manifest) -> None:
    """From here on this edition is the one that counts for its week."""
    latest = load(workspace.store, LATEST, Latest) or Latest()
    if latest.chosen.get(manifest.week) != manifest.edition:
        latest.chosen[manifest.week] = manifest.edition
        save(workspace.store, LATEST, latest)


def write_history(workspace: Workspace) -> None:
    latest = load(workspace.store, LATEST, Latest) or Latest()
    workspace.store.write(HISTORY, history(workspace, latest).encode())


def came_from(workspace: Workspace, manifest: Manifest) -> list[Manifest]:
    """This edition and the ones it was made from, back to the one that was made whole."""
    line = [manifest]
    while line[-1].based_on:
        earlier = load_manifest(workspace, line[-1].based_on)
        if earlier is None or earlier in line:
            break
        line.append(earlier)
    return line


def replaced(workspace: Workspace, name: str, file: str) -> bool:
    """Whether the edition that counts for the week says something else in this file by now."""
    old = load_manifest(workspace, name)
    if old is None:
        return False
    counts = latest_delivered(workspace, before=_day_after(old.week))
    if counts is None or counts.week != old.week or counts.edition == name:
        return False
    line = came_from(workspace, counts)
    names = [manifest.edition for manifest in line]
    if name not in names:
        return True  # an edition made whole, from research of its own
    return any(file in manifest.rewritten for manifest in line[: names.index(name)])


def _day_after(week: str) -> str:
    return (date.fromisoformat(week) + timedelta(days=1)).isoformat()


def next_revision(workspace: Workspace, week: str) -> str:
    numbers = [_order(name)[1] for name in edition_names(workspace) if name[:10] == week]
    return f"{week}-r{max(numbers, default=1) + 1}"


def edited_files(workspace: Workspace, manifest: Manifest, names: Sequence[str]) -> list[str]:
    """Files that no longer say what was delivered, because the owner changed them."""
    folder, store = f"{FOLDER}/{manifest.edition}", workspace.store
    return [
        name
        for name in names
        if name in manifest.files
        and (now := store.read(f"{folder}/{name}")) is not None
        and checksum(now) != manifest.files[name]
    ]


def history(workspace: Workspace, latest: Latest) -> str:
    parts = [
        "# Every edition, newest first",
        "The program writes this list. Nothing here is ever replaced by a newer edition.",
    ]
    for name in reversed(edition_names(workspace)[-IN_HISTORY:]):
        manifest = load_manifest(workspace, name)
        if manifest is None or manifest.stage is not Stage.DELIVERED:
            continue
        counts = latest.chosen.get(manifest.week) == name
        made = manifest.delivered or manifest.started
        lines = [f"- Made on {made.astimezone(NEW_YORK):%Y-%m-%d at %H:%M} New York time"]
        if manifest.based_on:
            looked = ", ".join(manifest.refreshed)
            lines.append(f"- From {manifest.based_on}, with a new look at: {looked}")
            lines.append(f"- Written again: {', '.join(manifest.rewritten)}")
        else:
            lines.append("- Made whole, from its own research")
        if manifest.edits_left_behind:
            files = ", ".join(manifest.edits_left_behind)
            lines.append(
                f"- Your own edits of these files are only in {manifest.based_on}: {files}"
            )
        lines.append(f"- {manifest.claims} claims from {manifest.sources_read} sources")
        lines.append(f"- {len(manifest.gaps)} coverage gaps")
        if manifest.services:
            lines.append(f"- Charged for making it: {usd(charged(manifest.services))}")
        parts += [f"## {name}{' (this one counts)' if counts else ''}", "\n".join(lines)]
    return "\n\n".join(parts) + "\n"


def missing_edition(workspace: Workspace) -> Edition | None:
    """This week's edition, if the last one came and this one is late. GitHub can drop a run."""
    now = workspace.now()
    week = edition_for(now)
    late_from = datetime.combine(week.monday + timedelta(days=1), time(12), NEW_YORK)
    if now < late_from:
        return None
    before = (week.monday - timedelta(days=7)).isoformat()
    newest = latest_delivered(workspace)
    # Only the week before: if the schedule is switched off, this must not go on for ever.
    return week if newest and newest.week == before else None
