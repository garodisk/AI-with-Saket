"""The program's record of a batch's visuals, and where their files are.

visuals/<batch>/visuals.json            the record
visuals/<batch>/<name>/visual.json      the file to edit
visuals/<batch>/<name>/v2/…             a finished version, which is never changed. A story's
                                        first ones are only words, until the owner confirms them
"""

from datetime import datetime

from pydantic import Field

from saket_os.drafts.book import fingerprint
from saket_os.errors import OwnerError
from saket_os.evidence import Claim, Record
from saket_os.store import Store, load, save
from saket_os.usage import Line
from saket_os.visuals.plan import Kind, Size, Visual

FOLDER = "visuals"
EDITABLE = "visual.json"


class Version(Record):
    number: int
    made: datetime
    request: str = ""  # what the owner asked for. Private
    words_by: str = ""  # the provider that wrote them, or empty if the owner did
    files: dict[str, str]  # every file, with its checksum
    claims: dict[str, str]  # each claim it used, and what the claim said then
    used: list[Line] = Field(default_factory=list)  # the services that this version needed

    @property
    def drawn(self) -> bool:
        return any(name.endswith(".png") for name in self.files)


class Made(Record):
    id: str
    kind: Kind
    size: Size
    title: str
    draft: str = ""  # the draft it belongs to
    versions: list[Version]

    @property
    def latest(self) -> Version:
        return self.versions[-1]


class Shelf(Record):
    batch: str
    visuals: list[Made] = Field(default_factory=list)

    def find(self, name: str) -> Made:
        for made in self.visuals:
            if made.id == name:
                return made
        raise OwnerError(f"There is no visual with that name in {self.batch}")

    def next_name(self, kind: Kind) -> str:
        used = [int(made.id.rsplit("-", 1)[1]) for made in self.visuals if made.kind is kind]
        return f"{kind.value}-{max(used, default=0) + 1}"


def shelf_path(batch: str) -> str:
    return f"{FOLDER}/{batch}/visuals.json"


def load_shelf(store: Store, batch: str) -> Shelf:
    return load(store, shelf_path(batch), Shelf) or Shelf(batch=batch)


def save_shelf(store: Store, shelf: Shelf) -> None:
    save(store, shelf_path(shelf.batch), shelf)


def place_of(batch: str, name: str) -> str:
    return f"{FOLDER}/{batch}/{name}"


def version_place(batch: str, name: str, number: int) -> str:
    return f"{place_of(batch, name)}/v{number}"


def editable(store: Store, batch: str, name: str) -> Visual:
    """What the file says now, which may include the owner's own changes."""
    path = f"{place_of(batch, name)}/{EDITABLE}"
    content = store.read(path)
    if content is None:
        raise OwnerError(f"{path} is gone")
    try:
        return Visual.model_validate_json(content)
    except ValueError:
        raise OwnerError(f"{path} doesn't have the right shape any more") from None


def needs_a_yes(made: Made) -> str:
    """What to say when somebody wants the pages of a story that is only words so far."""
    return (
        f"{made.id} is only words so far. When every slide's text is right: "
        f"`saket visuals draw {made.id}`"
    )


def is_outdated(made: Made, claims: dict[str, Claim]) -> bool:
    """Whether a claim it rests on was corrected or withdrawn since."""
    return any(
        name not in claims or fingerprint(claims[name]) != seen
        for name, seen in made.latest.claims.items()
    )
