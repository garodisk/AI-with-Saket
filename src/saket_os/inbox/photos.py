"""Brings what the owner picked in Google Photos into the private inbox, each file once."""

import tempfile
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from pydantic import Field

from saket_os.errors import OwnerError, ServiceError
from saket_os.evidence import Record
from saket_os.google.photos import (
    MOST_AT_ONCE,
    EndedError,
    Picked,
    Picking,
    PickKind,
    Readiness,
)
from saket_os.inbox.folder import Kind, file_checksum, kind_of
from saket_os.inbox.library import MEDIA, register
from saket_os.inbox.work import Handled, load_log
from saket_os.research.ledger import INBOX
from saket_os.store import load, save
from saket_os.video.ffmpeg import look_at
from saket_os.workspace import Workspace

RECORD = f"{INBOX}/photos.json"
NOT_THE_ORIGINAL = "Google Photos' own copy, not the original file"
FROM_PHOTOS = "from Google Photos, as it was taken"


class Imported(Record):
    name: str
    taken: datetime
    width: int
    height: int
    checksum: str
    item: str  # its name in the inbox

    def is_same(self, picked: Picked) -> bool:
        """Google may give a file another ID next time. Its name, time and size stay."""
        mine = (self.name, self.taken, self.width, self.height)
        return mine == (picked.name, picked.taken, picked.width, picked.height)


class Photos(Record):
    picking: Picking | None = None
    imported: dict[str, Imported] = Field(default_factory=dict)  # by Google's ID


@dataclass
class Brought:
    new: list[Handled] = field(default_factory=list)
    known: list[Handled] = field(default_factory=list)  # already here, so not fetched or kept twice
    later: list[str] = field(default_factory=list)  # Google is still preparing these
    missed: list[str] = field(default_factory=list)  # not sent this time. The link stays open
    failed: list[str] = field(default_factory=list)  # won't work next time either, and why
    chosen: bool = True


def begin(workspace: Workspace, most: int) -> Picking:
    if not 1 <= most <= MOST_AT_ONCE:
        raise OwnerError(f"Between 1 and {MOST_AT_ONCE} files can be picked at once")
    state = _state(workspace)
    open_one = state.picking
    if open_one and open_one.until > workspace.now():
        try:
            if workspace.photos().look(open_one).chosen:
                raise OwnerError("You picked files already. Bring them in first")
            if open_one.most == most:
                return open_one
            workspace.photos().end(open_one)
        except EndedError:
            pass
    state.picking = workspace.photos().begin(most)
    save(workspace.store, RECORD, state)
    return state.picking


def bring_in(
    workspace: Workspace, wait: bool = False, sleep: Callable[[float], None] = time.sleep
) -> Brought:
    state, photos = _state(workspace), workspace.photos()
    if state.picking is None:
        raise OwnerError("Nothing was picked. Get a link with `saket photos pick` first")
    try:
        picking = photos.look(state.picking)
        waited = 0.0
        while wait and not picking.chosen and waited < picking.patience_seconds:
            sleep(picking.look_again_seconds)
            waited += max(picking.look_again_seconds, 1)
            picking = photos.look(picking)
        if not picking.chosen:
            return Brought(chosen=False)
        chosen = photos.picked(picking)
    except EndedError:
        state.picking = None
        save(workspace.store, RECORD, state)
        raise
    result = Brought()
    for item in chosen:
        _bring_one(workspace, state, picking, item, result)
        save(workspace.store, RECORD, state)  # after each, so that a stopped run carries on
    if not result.later and not result.missed:
        photos.end(picking)
        state.picking = None
        save(workspace.store, RECORD, state)
    return result


def _state(workspace: Workspace) -> Photos:
    return load(workspace.store, RECORD, Photos) or Photos()


def _bring_one(
    workspace: Workspace, state: Photos, picking: Picking, item: Picked, result: Brought
) -> None:
    here = {handled.id: handled for handled in load_log(workspace.store).items.values()}
    before = state.imported.get(item.id) or next(
        (one for one in state.imported.values() if one.is_same(item)), None
    )
    if before and before.item in here:
        result.known.append(here[before.item])
        return
    video = item.kind is PickKind.VIDEO
    # Before it is fetched. FFmpeg decides about a video, because it reads far more kinds.
    if not video and kind_of(item.name) not in MEDIA:
        result.failed.append(f"{item.name} (this kind of file isn't supported)")
        return
    if item.readiness is Readiness.PROCESSING:
        result.later.append(item.name)
        return
    if item.readiness is Readiness.FAILED:
        result.failed.append(f"{item.name} (Google couldn't prepare it)")
        return
    inbox = workspace.open_inbox()
    with tempfile.TemporaryDirectory() as folder:
        file = Path(folder) / f"picked{Path(item.name).suffix.lower()}"
        try:
            workspace.photos().fetch(picking, item, file)
        except EndedError:
            raise
        except ServiceError as error:
            if error.status == 401:  # the sign-in, so every file would fail
                raise
            (result.failed if error.for_good else result.missed).append(f"{item.name} ({error})")
            return
        same = load_log(workspace.store).items.get(inbox.fingerprint(file))
        if same:
            handled = same
            result.known.append(handled)
        else:
            try:
                seconds = look_at(file).seconds if video else 0.0
            except OwnerError as error:
                result.failed.append(f"{item.name} ({error})")
                return
            facts: dict[str, Any] = {"taken": item.taken, "seconds": seconds}
            facts |= {"width": item.width, "height": item.height}
            facts |= {"kind": Kind.CLIP} if video else {}  # its name may not say so
            added = inbox.add(file, item.name).model_copy(update=facts)
            remark = NOT_THE_ORIGINAL if video else FROM_PHOTOS
            (handled,) = register(workspace, [added], remark)
            result.new.append(handled)
        state.imported[item.id] = Imported(
            name=item.name,
            taken=item.taken,
            width=item.width,
            height=item.height,
            checksum=file_checksum(file),
            item=handled.id,
        )
