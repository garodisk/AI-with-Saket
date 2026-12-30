"""One publishing command at a time: on this computer, and between computers and GitHub."""

import os
import platform
import sys
import time
import uuid
from collections.abc import Generator
from contextlib import contextmanager, suppress
from datetime import datetime, timedelta
from typing import IO

from saket_os.errors import OwnerError
from saket_os.evidence import Record
from saket_os.settings import RunMode
from saket_os.store import checksum, load, save
from saket_os.workspace import Workspace

if sys.platform == "win32":
    import msvcrt

    def _lock(file: IO[str]) -> None:
        msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)
else:
    import fcntl

    def _lock(file: IO[str]) -> None:
        fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)


FOLDER, TURN = "publishing", "turn-"  # beside the queue, a folder that is there already
LONGEST = timedelta(minutes=45)  # GitHub stops a send after 30. A turn nobody gave back ends here
SETTLE_SECONDS = 3.0  # until another computer can see in Drive what this one wrote


class Turn(Record):
    until: datetime | None = None


@contextmanager
def alone(workspace: Workspace) -> Generator[None]:
    """Only one command at a time may change the queue, wherever it runs."""
    folder = workspace.local.root / "publishing"
    folder.mkdir(parents=True, exist_ok=True)
    with (folder / "one-at-a-time").open("w") as file:
        try:
            _lock(file)
        except OSError:
            raise OwnerError(
                "Another publish command is still running. Try again when it has finished"
            ) from None
        if workspace.mode is not RunMode.PRODUCTION:
            yield  # practice stays on this computer
            return
        with _shared_turn(workspace):
            yield


@contextmanager
def _shared_turn(workspace: Workspace) -> Generator[None]:
    """Drive has no locks. So each computer first says that it wants to, and only then looks.

    Of two that start together, at least one sees the other and stops. Perhaps both do.
    """
    try:
        _say_so(workspace)
        time.sleep(SETTLE_SECONDS)
        _look(workspace)
        yield
    finally:
        with suppress(OwnerError):  # what was done is done, and the turn ends by itself
            save(workspace.store, _mine(workspace), Turn())


def still_alone(workspace: Workspace) -> None:
    """Right before something goes out. A long upload or a sleeping laptop can outlast a turn."""
    if workspace.mode is RunMode.PRODUCTION:
        _say_so(workspace)
        _look(workspace)


def _say_so(workspace: Workspace) -> None:
    save(workspace.store, _mine(workspace), Turn(until=workspace.now() + LONGEST))


def _look(workspace: Workspace) -> None:
    store, mine = workspace.store, _mine(workspace)
    for name in store.names(FOLDER):
        other = f"{FOLDER}/{name}"
        turn = load(store, other, Turn) if name.startswith(TURN) and other != mine else None
        if turn and turn.until and turn.until > workspace.now():
            minutes = int((turn.until - workspace.now()).total_seconds() // 60) + 1
            raise OwnerError(
                "Another computer, or GitHub, is publishing now. Try again when it has finished. "
                f"If it was cut off, its turn ends by itself in {minutes} minutes"
            )


def _mine(workspace: Workspace) -> str:
    return f"{FOLDER}/{TURN}{_this_place(workspace)}.json"


def _this_place(workspace: Workspace) -> str:
    """The same for each run here, and never copied along with the files to another computer."""
    if os.environ.get("GITHUB_ACTIONS") == "true":
        return f"github-{os.environ.get('GITHUB_JOB', 'job')}"  # one of each job runs at a time
    # The network card tells two computers apart that have the same name and folders.
    here = f"{uuid.getnode()} {platform.node()} {workspace.local.root.resolve()}"
    return f"computer-{checksum(here.encode())[:12]}"
