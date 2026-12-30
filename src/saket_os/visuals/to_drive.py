"""Copies visuals that were made as practice to Drive, with every version. No model is asked."""

from collections.abc import Collection
from pathlib import PurePosixPath

from saket_os.errors import OwnerError
from saket_os.research.versions import Manifest, edition_names, load_manifest, manifest_path
from saket_os.store import Store, checksum, load
from saket_os.visuals.book import EDITABLE, Made, load_shelf, place_of, save_shelf
from saket_os.workspace import Workspace


def same_edition(practice: Store, workspace: Workspace, name: str) -> str:
    """An edition may have another name in Drive. The moment it was started stays the same."""
    manifest = load(practice, manifest_path(name), Manifest)
    if manifest is None:
        raise OwnerError("There is no practice edition with that name")
    for other in edition_names(workspace):
        found = load_manifest(workspace, other)
        if found and found.started == manifest.started:
            return other
    raise OwnerError(f"Put the edition in Drive first: `saket research to-drive {name}`")


def copy_visuals(
    practice: Store, store: Store, name: str, edition: str, wanted: Collection[str] = ()
) -> None:
    """All of them, or only the wanted ones. A version that is in Drive is never changed."""
    mine, theirs = load_shelf(practice, name), load_shelf(store, edition)
    chosen = {visual: mine.find(visual) for visual in wanted} or {m.id: m for m in mine.visuals}
    there = {made.id: made for made in theirs.visuals}
    ours = {made.id: made for made in mine.visuals}
    for visual, made in there.items():
        versions = ours[visual].versions if visual in ours else []
        if made.versions != versions[: len(made.versions)]:
            raise OwnerError("Drive has other visuals for that edition. Nothing was changed")
    for visual, made in chosen.items():
        if visual in there and len(made.versions) > len(there[visual].versions):
            _refuse_edited(store, edition, made)
    for made in chosen.values():
        done = len(there[made.id].versions) if made.id in there else 0
        old, new = place_of(name, made.id), place_of(edition, made.id)
        for version in made.versions[done:]:
            for file in version.files:
                path = f"v{version.number}/{file}"
                store.write(f"{new}/{path}", practice.read(f"{old}/{path}") or b"")
        if done < len(made.versions):
            for file in practice.names(old):
                if PurePosixPath(file).suffix and file != EDITABLE:  # a picture it was given
                    store.write(f"{new}/{file}", practice.read(f"{old}/{file}") or b"")
            finished = practice.read(f"{old}/v{made.latest.number}/{EDITABLE}") or b""
            store.write(f"{new}/{EDITABLE}", finished)
    kept = there | chosen
    shelf = [kept[made.id] for made in mine.visuals if made.id in kept]
    save_shelf(store, mine.model_copy(update={"batch": edition, "visuals": shelf}))  # last


def _refuse_edited(store: Store, edition: str, made: Made) -> None:
    """The file to edit in Drive must still be one that the program wrote."""
    now = store.read(f"{place_of(edition, made.id)}/{EDITABLE}")
    if now is not None and checksum(now) not in {v.files.get(EDITABLE) for v in made.versions}:
        raise OwnerError(f"{made.id} was edited in Drive since. Nothing was changed")
