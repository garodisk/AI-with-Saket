"""Opens an edition's newsletter, and writes it if there is none."""

import re

from saket_os.drafts.book import load_book
from saket_os.drafts.settings import load_draft_settings
from saket_os.errors import OwnerError
from saket_os.newsletter.desk import Desk
from saket_os.newsletter.master import PERSPECTIVE, own_words
from saket_os.newsletter.writing import IssueWriter, for_readers
from saket_os.research.ledger import INBOX, batch_material
from saket_os.research.versions import FOLDER as EDITIONS
from saket_os.research.versions import came_from, load_manifest
from saket_os.research.weekly import STORY
from saket_os.research.writing import WITHOUT_LINK, Material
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


def _for_readers(summary: str, material: Material) -> list[str]:
    """Headlines that rest only on published sources. The summary has private ones too."""
    parts = STORY.split(summary)[1:]
    found = []
    for title, body in zip(parts[::2], parts[1::2], strict=True):
        rests_on = set(re.findall(r"\bs-[0-9a-f]{10}\b", body))
        if rests_on and rests_on <= set(material.sources) and WITHOUT_LINK not in body:
            found.append(title.strip())
    return found


def write_issue(workspace: Workspace, desk: Desk) -> None:
    """Without pictures. What the owner already said for an edition it came from is kept."""
    if desk.exists():
        return
    summary = workspace.store.read(f"{EDITIONS}/{desk.batch}/executive-summary.md") or b""
    manifest = load_manifest(workspace, desk.batch)
    earlier = ""
    for before in came_from(workspace, manifest)[1:] if manifest else []:
        earlier = own_words(desk_for(workspace, before.edition).takes().get(PERSPECTIVE, ""))
        if earlier:
            break
    desk.write(_for_readers(summary.decode(), desk.writer.material), earlier)
    if earlier:
        desk.use_takes()
