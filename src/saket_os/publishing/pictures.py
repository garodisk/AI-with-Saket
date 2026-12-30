"""The pictures or the document that a post carries, made from a finished visual.

They are kept in private storage, so that the exact files can be looked at on a phone before they
are approved.
"""

import io
import re
from collections.abc import Sequence
from dataclasses import dataclass, field

from PIL import Image

from saket_os.drafts.writing import PLACEHOLDER
from saket_os.errors import OwnerError
from saket_os.publishing.posts import About, Origin, Picture, Presenter
from saket_os.publishing.settings import Service
from saket_os.research.ledger import batch_material
from saket_os.store import checksum
from saket_os.visuals.book import (
    EDITABLE,
    Made,
    is_outdated,
    load_shelf,
    needs_a_yes,
    version_place,
)
from saket_os.visuals.plan import Origin as MadeBy
from saket_os.visuals.plan import Visual
from saket_os.workspace import Workspace

FOLDER = "publishing/pictures"
CAPTION = "caption.txt"
QUALITY = 95
NARROWEST, WIDEST = 0.75, 1.91  # what Instagram takes, as width by height
PAGE = re.compile(r"page-(\d+)\.png")


@dataclass(frozen=True)
class Shown:
    """What a post gets from a visual."""

    made: Made
    visual: Visual
    files: list[str]  # in private storage, in the order they are shown
    pictures: list[Picture] = field(default_factory=list)
    document: str = ""  # the checksum of a PDF, instead of pictures
    caption: str = ""

    @property
    def made_with_ai(self) -> bool:
        """A picture that a model made. Drawings by code from a model's plan aren't that."""
        used = [self.visual.picture, *(page.picture for page in self.visual.pages)]
        return any(picture and picture.origin is MadeBy.AI for picture in used)

    @property
    def to_check(self) -> list[str]:
        return self.visual.story.to_check if self.visual.story else []

    def origin(self, batch: str) -> Origin:
        seen = self.document or checksum("".join(p.checksum for p in self.pictures).encode())
        number = self.made.latest.number
        return Origin(
            batch=batch,
            name=self.made.id,
            version=number,
            checksum=seen,
            visual=self.made.id,
            visual_version=number,
        )

    def about(self, audience: str, language: str) -> About:
        story, slides = self.visual.story, len(self.visual.pages)
        shape = "document" if self.document else "carousel" if slides > 1 else "picture"
        return About(
            audience=story.audience if story else audience,
            format=shape,
            language=story.language if story else language,
            presenter=Presenter.NONE,
            topic=story.topic if story else "",
            opening=opening_of(self.visual.pages[0].heading),
            arc=story.arc.value if story else "",
            slides=how_many(slides),
            look=story.look if story else "",
        )


def opening_of(words: str) -> str:
    """The kind of a first line, so that openings can be compared."""
    if "?" in words:
        return "question"
    return "figure" if re.search(r"\d", words) else "statement"


def how_many(slides: int) -> str:
    if slides == 1:
        return "1"
    return "2 to 5" if slides <= 5 else "6 to 8" if slides <= 8 else "9 or more"


def is_visual(workspace: Workspace, batch: str, name: str) -> bool:
    return any(made.id == name for made in load_shelf(workspace.store, batch).visuals)


def shown(workspace: Workspace, batch: str, name: str, service: Service) -> Shown:
    """The newest version's files, as this service takes them."""
    store = workspace.store
    made = load_shelf(store, batch).find(name)
    if not made.latest.drawn:
        raise OwnerError(needs_a_yes(made))
    refuse_outdated(workspace, batch, name)
    place = version_place(batch, name, made.latest.number)
    visual = Visual.model_validate_json(_file(workspace, place, made, EDITABLE))
    if PLACEHOLDER.search(visual.model_dump_json()):
        raise OwnerError("It still has a place to fill in, such as [Your take: …]")
    caption = _file(workspace, place, made, CAPTION).decode() if visual.story else ""
    if service is Service.LINKEDIN and len(visual.pages) > 1:
        file = f"{name}.pdf"
        seen = checksum(_file(workspace, place, made, file))
        return Shown(made, visual, [f"{place}/{file}"], document=seen, caption=caption)
    numbers = sorted(int(found[1]) for f in made.latest.files if (found := PAGE.fullmatch(f)))
    files, pictures = [], []
    for number in numbers:
        path = f"{FOLDER}/{batch}/{name}-v{made.latest.number}/slide-{number}.jpg"
        content = store.read(path)
        if content is None:
            content = _as_jpeg(_file(workspace, place, made, f"page-{number}.png"), service)
            store.write(path, content)
        files.append(path)
        alt_text = visual.pages[number - 1].alt_text.strip()
        pictures.append(Picture(checksum=checksum(content), alt_text=alt_text))
    return Shown(made, visual, files, pictures, caption=caption)


def _file(workspace: Workspace, place: str, made: Made, name: str) -> bytes:
    """A file of a finished version, if it is still the one that was made."""
    content = workspace.store.read(f"{place}/{name}")
    if content is None or checksum(content) != made.latest.files.get(name):
        raise OwnerError(
            f"{name} of {made.id} isn't the one that was made. `saket visuals render` makes a "
            "new version from the file to edit"
        )
    return content


def _as_jpeg(png: bytes, service: Service) -> bytes:
    """Instagram takes nothing else."""
    with Image.open(io.BytesIO(png)) as picture:
        shape = picture.width / picture.height
        if service is Service.INSTAGRAM and not NARROWEST <= shape <= WIDEST:
            raise OwnerError("Instagram doesn't take a picture of that shape")
        done = io.BytesIO()
        picture.convert("RGB").save(done, "JPEG", quality=QUALITY, subsampling=0, optimize=True)
    return done.getvalue()


def refuse_outdated(workspace: Workspace, batch: str, name: str) -> None:
    made = load_shelf(workspace.store, batch).find(name)
    if is_outdated(made, dict(batch_material(workspace.store, batch).claims)):
        raise OwnerError("A fact in this visual was corrected. Revise the visual first")


def check_visual(workspace: Workspace, origin: Origin) -> None:
    made = load_shelf(workspace.store, origin.batch).find(origin.visual)
    refuse_outdated(workspace, origin.batch, origin.visual)
    if made.latest.number != origin.visual_version:
        raise OwnerError("The visual changed since this post was prepared. Prepare it again")


def stored(
    workspace: Workspace, files: Sequence[str], seen: Sequence[str]
) -> list[tuple[str, bytes]]:
    """The files that were approved, and no others."""
    found = []
    for path, wanted in zip(files, seen, strict=True):
        content = workspace.store.read(path)
        if content is None or checksum(content) != wanted:
            raise OwnerError("A picture isn't the one that was approved. Prepare the post again")
        found.append((path.rsplit("/", 1)[1], content))
    return found
