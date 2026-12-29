"""Copies a newsletter that was made as practice to Drive, with every version and every picture.

Nothing is written again by a model. A finished version in Drive is never changed, and neither is
a file that the owner edited there.
"""

from collections.abc import Sequence

from saket_os.drafts.book import Book, load_book, save_book
from saket_os.errors import OwnerError
from saket_os.newsletter.desk import PREVIEW, Issued, Packed, folder
from saket_os.newsletter.package import PLACES
from saket_os.store import Store, checksum, load, save
from saket_os.visuals.to_drive import copy_visuals, same_edition
from saket_os.workspace import Workspace

RECORD, MASTER, TAKE = "newsletter.json", "newsletter.md", "my-take.md"


def newsletter_to_drive(practice: Store, workspace: Workspace, name: str) -> str:
    """The name of the edition in Drive that the newsletter now belongs to."""
    store = workspace.store
    mine = load(practice, f"{folder(name)}/{RECORD}", Issued)
    if mine is None or not mine.versions:
        raise OwnerError("There is no finished practice newsletter for that edition")
    edition = same_edition(practice, workspace, name)
    place = folder(edition)
    theirs = load(store, f"{place}/{RECORD}", Issued)
    if theirs and theirs.versions != mine.versions[: len(theirs.versions)]:
        raise OwnerError("Drive has another newsletter for that edition. Nothing was changed")
    if theirs and _edited(store, place, [*theirs.versions, *mine.versions]):
        raise OwnerError("The newsletter was edited in Drive since. Nothing was changed")
    copy_visuals(practice, store, name, edition)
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


def _edited(store: Store, place: str, versions: Sequence[Packed]) -> bool:
    """Whether the master there is none that the program wrote. A stopped copy may be newer."""
    present = store.read(f"{place}/{MASTER}")
    return present is not None and checksum(present) not in {v.files[MASTER] for v in versions}


def _copy_drafts(practice: Store, store: Store, name: str, edition: str) -> None:
    """Only the newsletter's own drafts. The posts of the week stay where they are."""
    mine = load_book(practice, name)
    theirs = load_book(store, edition)
    ours = [draft for draft in mine.drafts if draft.latest.file.startswith("newsletter/")]
    kept = [draft for draft in theirs.drafts if draft.id not in {one.id for one in ours}]
    save_book(store, Book(batch=edition, edition=theirs.edition, drafts=[*kept, *ours]))
