"""Opens an edition's newsletter, and writes it if there is none."""

from saket_os.drafts.book import load_book
from saket_os.drafts.settings import load_draft_settings
from saket_os.errors import OwnerError
from saket_os.newsletter.desk import Desk
from saket_os.newsletter.master import PERSPECTIVE, own_words
from saket_os.newsletter.writing import IssueWriter, for_readers
from saket_os.research.ledger import INBOX, batch_material
from saket_os.research.versions import FOLDER as EDITIONS
from saket_os.research.versions import load_manifest
from saket_os.research.weekly import highlights
from saket_os.settings import Job
from saket_os.visuals.settings import load_visual_settings
from saket_os.workspace import Workspace


def desk_for(workspace: Workspace, edition: str) -> Desk:
    if edition.startswith(f"{INBOX}-"):
        raise OwnerError("A newsletter is made from an edition, not from an inbox item")
    book = load_book(workspace.store, edition)
    book.edition = edition
    writer = IssueWriter(
        workspace.provider(Job.WRITE),
        workspace.store,
        load_draft_settings(),
        for_readers(batch_material(workspace.store, edition)),
        book,
        workspace.now,
    )
    return Desk(
        workspace.store, edition, writer, load_visual_settings(), workspace.now, workspace.printer
    )


def write_issue(workspace: Workspace, desk: Desk) -> None:
    """Without pictures. What the owner already said for the edition it came from is kept."""
    if desk.exists():
        return
    summary = workspace.store.read(f"{EDITIONS}/{desk.batch}/executive-summary.md") or b""
    manifest = load_manifest(workspace, desk.batch)
    earlier = ""
    if manifest and manifest.based_on:
        before = desk_for(workspace, manifest.based_on).takes()
        earlier = own_words(before.get(PERSPECTIVE, ""))
    desk.write([story.title for story in highlights(summary.decode())], earlier)
    if earlier:
        desk.use_takes()
