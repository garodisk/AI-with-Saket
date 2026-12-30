"""The owner's recordings and pictures: what there is, what awaits editing, and one file of them."""

from collections.abc import Iterable
from pathlib import Path

from saket_os.editions import NEW_YORK
from saket_os.errors import OwnerError
from saket_os.inbox.folder import Item, Kind, kind_of
from saket_os.inbox.work import RECORD, Handled, Handler, State, load_log
from saket_os.store import save
from saket_os.video.ffmpeg import look_at
from saket_os.visuals.pictures import taken_in
from saket_os.workspace import Workspace

MEDIA = {Kind.CLIP: State.WAITING_FOR_VIDEO, Kind.PICTURE: State.READY_TO_USE}
FOLDER = "media"  # copies on this computer, which can be fetched again
NEEDS_CONVERTING = {".heic", ".heif"}


def register(workspace: Workspace, items: Iterable[Item], remark: str = "") -> list[Handled]:
    """Writes down recordings and pictures that are new, and gives every one its name."""
    now, store = workspace.now(), workspace.store
    log, found, new = load_log(store), [], False
    for item in items:
        if item.kind not in MEDIA:
            continue
        if item.fingerprint not in log.items:
            log.items[item.fingerprint] = Handled(
                id=Handler.name_of(item, now),
                item=item,
                state=MEDIA[item.kind],
                attempts=1,
                at=now,
                remark=remark,
            )
            new = True
        found.append(log.items[item.fingerprint])
    if new:
        save(store, RECORD, log)
    return found


def add_file(workspace: Workspace, file: Path) -> tuple[Handled, bool]:
    """A file from this computer. The second answer says if it wasn't in the inbox yet."""
    if kind_of(file.name) not in MEDIA:
        raise OwnerError("Only recordings and pictures can be added")
    inbox = workspace.open_inbox()
    same = load_log(workspace.store).items.get(inbox.fingerprint(file))
    if same:
        return same, False
    about = look_at(file)
    facts = {"seconds": about.seconds, "width": about.width, "height": about.height}
    (handled,) = register(workspace, [inbox.add(file, file.name).model_copy(update=facts)])
    return handled, True


def all_media(workspace: Workspace) -> list[Handled]:
    kept = [h for h in load_log(workspace.store).items.values() if h.item.kind in MEDIA]
    return sorted(kept, key=lambda handled: handled.at)


def named(workspace: Workspace, name: str) -> Handled:
    """By the name the program gave it, or by its own file name if only one file has it."""
    media = all_media(workspace)
    found = [handled for handled in media if handled.id == name] or [
        handled for handled in media if handled.item.name.casefold() == name.casefold()
    ]
    if len(found) > 1:
        raise OwnerError("Several files have that name. Use the name that starts with inbox-")
    if not found:
        raise OwnerError("There is no recording or picture with that name. See `saket inbox media`")
    return found[0]


def brought_here(workspace: Workspace, handled: Handled) -> Path:
    """A copy on this computer. The one in the inbox stays as it is."""
    suffix = Path(handled.item.name).suffix.lower() or ".mp4"
    folder = workspace.local.root / FOLDER
    folder.mkdir(parents=True, exist_ok=True)
    place = folder / f"{handled.id}{suffix}"
    if not place.exists():
        workspace.open_inbox().fetch(handled.item, place)
    if suffix not in NEEDS_CONVERTING:
        return place
    usable = place.with_suffix(".jpg")
    if not usable.exists():
        usable.write_bytes(taken_in(place.read_bytes()))
    return usable


def mark_used(workspace: Workspace, names: Iterable[str], where: str) -> None:
    log, wanted = load_log(workspace.store), set(names)
    for handled in log.items.values():
        if handled.id in wanted and where not in handled.used_in:
            handled.used_in.append(where)
            if handled.item.kind is Kind.CLIP:
                handled.state = State.IN_VIDEO
    save(workspace.store, RECORD, log)


def described(handled: Handled) -> str:
    """One line for the owner, private because of the file's name."""
    item, facts = handled.item, []
    if item.seconds:
        facts.append(f"{int(item.seconds) // 60}:{int(item.seconds) % 60:02d}")
    if item.width:
        facts.append(f"{item.width}x{item.height}")
    facts.append(f"{item.size / 1_000_000:.1f} MB")
    facts.append(f"{(item.taken or item.changed).astimezone(NEW_YORK):%d %b %H:%M}")
    used = f"used in {', '.join(handled.used_in)}" if handled.used_in else "not used yet"
    facts.append("awaits editing" if handled.state is State.WAITING_FOR_VIDEO else used)
    if handled.remark:
        facts.append(handled.remark)
    kind = "recording" if item.kind is Kind.CLIP else "picture"
    return f"{handled.id}  {kind}  {item.name}  ({', '.join(facts)})"
