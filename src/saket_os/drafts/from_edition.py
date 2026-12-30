"""What drafts are made from: a batch's checked claims, and the ideas of an edition."""

from saket_os.drafts.book import load_book
from saket_os.drafts.settings import load_draft_settings
from saket_os.drafts.writing import DraftWriter
from saket_os.errors import OwnerError
from saket_os.evidence import SourceKind
from saket_os.feedback.examples import liked_texts
from saket_os.research.answers import Idea, Ideas
from saket_os.research.ledger import batch_material, rests_on, usable_claims
from saket_os.research.versions import FOLDER as EDITIONS
from saket_os.settings import Job
from saket_os.store import load
from saket_os.workspace import Workspace

UNUSABLE_IDEA = (
    "That idea rests on something that is private or was withdrawn or corrected since. Choose "
    "another one"
)


def writer_for(workspace: Workspace, edition: str) -> DraftWriter:
    book = load_book(workspace.store, edition)
    book.edition = edition
    material = batch_material(workspace.store, edition)
    # What the owner said, as it stands after corrections. A withdrawn part is gone from here too.
    own = [
        claim.quote
        for claim in material.claims.values()
        if material.sources[claim.source_id].kind is SourceKind.OWNER
    ]
    return DraftWriter(
        workspace.provider(Job.WRITE),
        workspace.store,
        load_draft_settings(),
        material,
        book,
        workspace.now,
        "\n".join(own),
        liked_texts(workspace.store),
    )


def edition_ideas(workspace: Workspace, edition: str) -> Ideas:
    found = load(workspace.store, f"{EDITIONS}/{edition}/ideas.json", Ideas)
    return found or Ideas(ideas=[], shortlist=[], reason_for_shortfall="")


def usable_ideas(workspace: Workspace, edition: str) -> list[Idea]:
    """Those that a public piece may be made from."""
    ideas = edition_ideas(workspace, edition).ideas
    usable = usable_claims(workspace, edition)
    return [idea for idea in ideas if rests_on(idea.claim_ids, usable)]


def chosen_idea(workspace: Workspace, edition: str, number: int) -> Idea:
    """By its place in ideas.json, starting at 1."""
    ideas = edition_ideas(workspace, edition).ideas
    if not 1 <= number <= len(ideas):
        raise OwnerError(f"The edition has {len(ideas)} ideas. Choose one by its number")
    idea = ideas[number - 1]
    if not rests_on(idea.claim_ids, usable_claims(workspace, edition)):
        raise OwnerError(UNUSABLE_IDEA)
    return idea
