"""Copies a newsletter that was made as practice to Drive, with every version and every picture.

Nothing is written again by a model. A finished version in Drive is never changed, and neither is
a file that the owner edited there.
"""

from pathlib import PurePosixPath

from saket_os.drafts.book import Book, load_book, save_book
from saket_os.errors import OwnerError
from saket_os.newsletter.desk import PREVIEW, Issued, folder
from saket_os.newsletter.package import PLACES
from saket_os.research.versions import Manifest, edition_names, load_manifest, manifest_path
from saket_os.store import Store, checksum, load, save
from saket_os.visuals.book import FOLDER as VISUALS
from saket_os.visuals.book import load_shelf, save_shelf
from saket_os.workspace import Workspace

RECORD, MASTER, TAKE = "newsletter.json", "newsletter.md", "my-take.md"


def newsletter_to_drive(practice: Store, workspace: Workspace, name: str) -> str:
    """The name of the edition in Drive that the newsletter now belongs to."""
    store = workspace.store
    mine = load(practice, f"{folder(name)}/{RECORD}", Issued)
    if mine is None or not mine.versions:
        raise OwnerError("There is no finished practice newsletter for that edition")
    edition = _same_edition(practice, workspace, name)
    place = folder(edition)
    theirs = load(store, f"{place}/{RECORD}", Issued)
    if theirs and theirs.versions != mine.versions[: len(theirs.versions)]:
        raise OwnerError("Drive has another newsletter for that edition. Nothing was changed")
    if theirs and _edited(store, place, theirs):
        raise OwnerError("The newsletter was edited in Drive since. Nothing was changed")
    _copy_visuals(practice, store, name, edition)
    done = len(theirs.versions) if theirs else 0
    for version in mine.versions[done:]:
        for file in [*version.files, *(f"{where}{PREVIEW}" for where in PLACES.values())]:
            path = f"v{version.number}/{file}"
            if content := practice.read(f"{folder(name)}/{path}"):
                store.write(f"{place}/{path}", content)
    store.write(f"{place}/{MASTER}", practice.read(f"{folder(name)}/{MASTER}") or b"")
    if store.read(f"{place}/{TAKE}") is None:
        store.write(f"{place}/{TAKE}", practice.read(f"{folder(name)}/{TAKE}") or b"")
    _copy_drafts(practice, store, name, edition)
    save(store, f"{place}/{RECORD}", mine.model_copy(update={"batch": edition}))  # last
    return edition


def _same_edition(practice: Store, workspace: Workspace, name: str) -> str:
    """An edition may have another name in Drive. The moment it was started stays the same."""
    manifest = load(practice, manifest_path(name), Manifest)
    if manifest is None:
        raise OwnerError("There is no practice edition with that name")
    for other in edition_names(workspace):
        found = load_manifest(workspace, other)
        if found and found.started == manifest.started:
            return other
    raise OwnerError(f"Put the edition in Drive first: `saket research to-drive {name}`")


def _edited(store: Store, place: str, theirs: Issued) -> bool:
    present = store.read(f"{place}/{MASTER}")
    return present is not None and checksum(present) != theirs.versions[-1].files[MASTER]


def _copy_visuals(practice: Store, store: Store, name: str, edition: str) -> None:
    mine, theirs = load_shelf(practice, name), load_shelf(store, edition)
    there = {made.id: made for made in theirs.visuals}
    ours = {made.id: made for made in mine.visuals}
    for visual, made in there.items():
        versions = ours[visual].versions if visual in ours else []
        if made.versions != versions[: len(made.versions)]:
            raise OwnerError("Drive has other visuals for that edition. Nothing was changed")
    for made in mine.visuals:
        done = len(there[made.id].versions) if made.id in there else 0
        old, new = f"{VISUALS}/{name}/{made.id}", f"{VISUALS}/{edition}/{made.id}"
        for version in made.versions[done:]:
            for file in version.files:
                path = f"v{version.number}/{file}"
                store.write(f"{new}/{path}", practice.read(f"{old}/{path}") or b"")
        if done < len(made.versions):
            for file in practice.names(old):
                if PurePosixPath(file).suffix:  # the file to edit, and a picture it was given
                    store.write(f"{new}/{file}", practice.read(f"{old}/{file}") or b"")
    save_shelf(store, mine.model_copy(update={"batch": edition}))


def _copy_drafts(practice: Store, store: Store, name: str, edition: str) -> None:
    """Only the newsletter's own drafts. The posts of the week stay where they are."""
    mine = load_book(practice, name)
    theirs = load_book(store, edition)
    ours = [draft for draft in mine.drafts if draft.latest.file.startswith("newsletter/")]
    kept = [draft for draft in theirs.drafts if draft.id not in {one.id for one in ours}]
    save_book(store, Book(batch=edition, edition=theirs.edition, drafts=[*kept, *ours]))
