"""A batch's evidence, read back from its sources.jsonl, with the owner's corrections.

A batch is a research edition or one item from the inbox. Both keep their evidence the same way.
"""

from collections.abc import Callable
from datetime import datetime
from urllib.parse import urlsplit

from pydantic import Field

from saket_os.errors import OwnerError
from saket_os.evidence import Access, Claim, Confidence, Nature, Record, Source, SourceKind
from saket_os.research.versions import FOLDER, latest_delivered, load_manifest
from saket_os.research.writing import LedgerLine, Material, presentation
from saket_os.store import Store, load, save
from saket_os.workspace import Workspace


class Correction(Record):
    text: str  # empty if the claim is withdrawn
    at: datetime


class Corrections(Record):
    claims: dict[str, Correction] = Field(default_factory=dict)


INBOX = "inbox"


def home(batch: str) -> str:
    """The folder that holds a batch's evidence."""
    return f"{INBOX}/{batch}" if batch.startswith(f"{INBOX}-") else f"{FOLDER}/{batch}"


def _path(batch: str) -> str:
    return f"{home(batch)}/corrections.json"


def chosen_batch(workspace: Workspace, name: str | None) -> str:
    """The one named, or the newest edition."""
    if name and name.startswith(f"{INBOX}-"):
        if workspace.store.read(f"{home(name)}/sources.jsonl") is None:
            raise OwnerError("There is no inbox item with that name, or it had nothing to use")
        return name
    manifest = load_manifest(workspace, name) if name else latest_delivered(workspace)
    if manifest is None or not manifest.files:
        raise OwnerError("There is no finished edition. Run `saket research run` first")
    return manifest.edition


def batch_material(store: Store, batch: str, private: bool = False) -> Material:
    """Claims as they stand now: corrected ones changed, withdrawn ones gone.

    What came from the owner's bookmarks is left out, unless `private` asks for it.
    """

    def wanted(line: LedgerLine) -> bool:
        # How others present things is inspiration for the owner, never a fact for a draft.
        return line.kind != SourceKind.INSTAGRAM and (
            private or line.access != Access.PRIVATE_EXPORT
        )

    return _read(store, batch, wanted)


def presentation_of(store: Store, batch: str) -> list[str]:
    """What the batch learned from how others present things. Never a fact."""
    found = _read(store, batch, lambda line: line.kind == SourceKind.INSTAGRAM)
    return presentation(found)


def _read(store: Store, batch: str, wanted: Callable[[LedgerLine], bool]) -> Material:
    content = store.read(f"{home(batch)}/sources.jsonl")
    if content is None:
        raise OwnerError(f"{batch} has no sources.jsonl")
    every = [LedgerLine.model_validate_json(line) for line in content.decode().splitlines()]
    lines = [line for line in every if wanted(line)]
    claims = [
        Claim(
            id=claim.id,
            text=claim.text,
            source_id=line.id,
            quote=claim.quote,
            confidence=Confidence(claim.confidence),
            caveat=claim.caveat,
            event=claim.event,
            nature=Nature(claim.nature),
        )
        for line in lines
        for claim in line.claims
    ]
    sources = {
        line.id: Source(
            id=line.id,
            url=line.url,
            title=line.title,
            publisher=_who(line),
            author=line.author,
            published=datetime.fromisoformat(line.published) if line.published else None,
            observed=datetime.fromisoformat(line.observed),
            kind=SourceKind(line.kind),
            access=Access(line.access),
            text="",
        )
        for line in lines
    }
    return Material(corrected(store, batch, claims), sources)


def _who(line: LedgerLine) -> str:
    """Whose page it is. Hacker News only links to it."""
    site = (urlsplit(line.url).hostname or "").removeprefix("www.")
    found_there = line.publisher.startswith("Hacker News") and site != "news.ycombinator.com"
    return site if found_there and site else line.publisher


def private_material(store: Store, batch: str) -> Material:
    """Everything in the file, with Instagram and the owner's bookmarks. For the owner only."""
    return _read(store, batch, lambda _line: True)


def corrected(store: Store, batch: str, claims: list[Claim]) -> dict[str, Claim]:
    corrections = (load(store, _path(batch), Corrections) or Corrections()).claims
    current = {}
    for claim in claims:
        change = corrections.get(claim.id)
        if change is None:
            current[claim.id] = claim
        elif change.text:
            # The owner's words replace the quote too, so that an old figure can't be cited.
            update = {
                "text": change.text,
                "quote": change.text,
                "caveat": "Corrected by the owner.",
            }
            current[claim.id] = claim.model_copy(update=update)
    return current


def correct(workspace: Workspace, batch: str, claim: str, text: str) -> None:
    """Changes a claim, or withdraws it if the text is empty. The files stay as they were."""
    ledger = workspace.store.read(f"{home(batch)}/sources.jsonl") or b""
    if f'"id":"{claim}"' not in ledger.decode():
        raise OwnerError(f"{batch} has no claim with that ID")
    corrections = load(workspace.store, _path(batch), Corrections) or Corrections()
    corrections.claims[claim] = Correction(text=text.strip(), at=workspace.now())
    save(workspace.store, _path(batch), corrections)
