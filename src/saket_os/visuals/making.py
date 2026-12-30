"""Asks for a visual's words, checks them, draws them and keeps every version."""

import re
from collections import Counter
from collections.abc import Callable, Collection, Sequence
from dataclasses import dataclass, field
from datetime import datetime

from saket_os.asking import ask, instructions
from saket_os.browser import Printer
from saket_os.drafts.book import fingerprint
from saket_os.drafts.settings import load_draft_settings
from saket_os.drafts.writing import PLACEHOLDER, invented_experiences
from saket_os.errors import OwnerError
from saket_os.evidence import (
    REMOVED,
    SourceKind,
    as_material,
    numbers,
    unknown_figures,
    unsupported_numbers,
    without_links,
)
from saket_os.preferences import owners_voice
from saket_os.providers import Provider, Request
from saket_os.research.answers import Language
from saket_os.research.writing import Material
from saket_os.store import Store, checksum
from saket_os.usage import Line
from saket_os.visuals.book import (
    EDITABLE,
    Made,
    Shelf,
    Version,
    editable,
    load_shelf,
    place_of,
    save_shelf,
    version_place,
)
from saket_os.visuals.page import sheet
from saket_os.visuals.plan import Kind, Layout, Origin, Page, Picture, Plan, Size, Visual
from saket_os.visuals.settings import VisualSettings
from saket_os.visuals.svg import Drawn, draw

LANGUAGES = {
    Language.ENGLISH: "English",
    Language.HINDI: "Hindi, in Devanagari",
    Language.HINGLISH: "Hinglish: spoken Hindi with the usual English words, in Latin letters",
}
FOR_STORIES = {
    Layout.FULL,
    Layout.SPLIT,
    Layout.TYPE,
    Layout.FIGURE,
    Layout.CHAT,
    Layout.VERSUS,
    Layout.LIST,
}
LAYOUTS = {
    Kind.CAROUSEL: set(Layout) - FOR_STORIES,
    Kind.INFOGRAPHIC: {Layout.POINTS, Layout.STEPS},
    Kind.DIAGRAM: {Layout.DIAGRAM},
    Kind.CHART: {Layout.CHART},
    Kind.COMPARISON: {Layout.COMPARE},
    Kind.COVER: {Layout.COVER},
}
USUAL_SIZE = {
    Kind.CAROUSEL: Size.PORTRAIT,
    Kind.STORY: Size.PORTRAIT,
    Kind.INFOGRAPHIC: Size.PORTRAIT,
    Kind.DIAGRAM: Size.WIDE,
    Kind.CHART: Size.SQUARE,
    Kind.COMPARISON: Size.SQUARE,
    Kind.COVER: Size.WIDE,
}
# How many items each layout can show well
ITEMS = {
    Layout.COVER: (0, 0),
    Layout.POINTS: (2, 5),
    Layout.STEPS: (2, 6),
    Layout.COMPARE: (2, 6),
    Layout.CHART: (2, 7),
    Layout.DIAGRAM: (2, 9),
    Layout.STATEMENT: (0, 0),
    Layout.CLOSING: (0, 0),
    Layout.FULL: (0, 0),
    Layout.SPLIT: (0, 0),
    Layout.TYPE: (0, 0),
    Layout.FIGURE: (1, 1),
    Layout.CHAT: (2, 4),
    Layout.VERSUS: (2, 2),
    Layout.LIST: (2, 4),
}
MOST_COLUMNS = 3
MOST_IN_A_ROW = 3
MOST_ROWS = 5


def words_on(page: Page) -> str:
    """Every word on the page and in its description, for the checks."""
    texts = [page.heading, page.body, page.alt_text, *page.columns]
    for item in page.items:
        texts += [item.name, item.text, *item.cells]
    texts += [arrow.label for arrow in page.arrows]
    return "\n".join(texts)


def _said(page: Page) -> dict[str, object]:
    """What a page says and rests on, whatever its look or picture is."""
    kept = {"heading", "body", "columns", "items", "arrows", "claim_ids"}
    return page.model_dump(include=kept)


def page_problems(page: Page) -> list[str]:
    """What the layout can't show."""
    found = []
    least, most = ITEMS[page.layout]
    if not least <= len(page.items) <= most:
        found.append(f"{page.layout.value} takes {least} to {most} items, not {len(page.items)}")
    if not page.heading.strip():
        found.append("It has no heading")
    if not page.alt_text.strip():
        found.append("It has no alt text")
    if page.layout is Layout.COMPARE:
        if not 1 <= len(page.columns) <= MOST_COLUMNS:
            found.append(f"A table has 1 to {MOST_COLUMNS} columns")
        if any(len(item.cells) != len(page.columns) for item in page.items):
            found.append("Every row needs exactly one cell for each column")
    if page.layout is Layout.CHART:
        for item in page.items:
            shown = {float(number) for number in numbers(item.text)}
            if item.value < 0 or item.value not in shown:
                found.append(f'The bar "{item.name}" must show its own value in its text')
    if page.layout is Layout.DIAGRAM:
        found += _diagram_problems(page)
    return found


def _diagram_problems(page: Page) -> list[str]:
    found = []
    names = [item.name for item in page.items]
    if len(set(names)) != len(names):
        found.append("Two boxes have the same name")
    in_row = Counter(item.row for item in page.items)
    if len(in_row) > MOST_ROWS or max(in_row.values(), default=0) > MOST_IN_A_ROW:
        found.append(f"A diagram has at most {MOST_ROWS} rows with {MOST_IN_A_ROW} boxes in each")
    if not page.arrows:
        found.append("It has no arrows")
    for arrow in page.arrows:
        if {arrow.from_name, arrow.to_name} - set(names) or arrow.from_name == arrow.to_name:
            found.append(f"An arrow from {arrow.from_name!r} doesn't join two different boxes")
    joined = {name for arrow in page.arrows for name in (arrow.from_name, arrow.to_name)}
    if alone := set(names) - joined:
        found.append(f"No arrow touches these boxes: {sorted(alone)}")
    order = {item.name: (item.row, k) for k, item in enumerate(page.items)}
    for arrow in page.arrows:
        one, other = order.get(arrow.from_name), order.get(arrow.to_name)
        if one and other and one[0] == other[0]:
            between = [k for row, k in order.values() if row == one[0]]
            if abs(between.index(one[1]) - between.index(other[1])) > 1:
                found.append("An arrow within a row can only join neighbours")
    return found


@dataclass
class Studio:
    """Makes and changes the visuals of one batch."""

    store: Store
    settings: VisualSettings
    material: Material
    batch: str
    printer: Callable[[], Printer]
    provider: Callable[[], Provider]
    provider_name: str
    now: Callable[[], datetime]
    own_words: str = ""  # what the owner wrote or said
    used: Callable[[], list[Line]] = list  # the services that this run needed so far
    left_out: int = 0  # pages whose facts couldn't be supported
    crowded: dict[int, list[str]] = field(default_factory=dict)  # texts too long for their place
    _shelf: Shelf | None = None

    @property
    def shelf(self) -> Shelf:
        if self._shelf is None:
            self._shelf = load_shelf(self.store, self.batch)
        return self._shelf

    # The words

    def make(
        self,
        kind: Kind,
        size: Size | None,
        subject: str,
        draft: str = "",
        language: Language = Language.ENGLISH,
    ) -> Made:
        size = size or USUAL_SIZE[kind]
        plan = self._ask("visual", kind, size, subject=subject, language=LANGUAGES[language])
        visual = self._checked(Visual(title=plan.title, kind=kind, size=size, pages=plan.pages))
        made = Made(
            id=self.shelf.next_name(kind),
            kind=kind,
            size=size,
            title=visual.title,
            draft=draft,
            versions=[],
        )
        return self._keep(made, visual, "", self.provider_name)

    def revise(self, name: str, request: str, page: int | None = None) -> Made:
        """A new version of what the file says now. Other pages stay exactly as they are."""
        made = self.shelf.find(name)
        current = editable(self.store, self.batch, name)
        if page is not None and not 1 <= page <= len(current.pages):
            raise OwnerError(f"It has {len(current.pages)} pages")
        self.own_words += f"\n{request}\n{self._typed(made, current)}"
        self._save_edit(made, current)
        plan = self._ask(
            "visual_change",
            made.kind,
            current.size,
            keep=current.pages if page else None,
            change=page,
            request=request,
            visual=current.model_dump(mode="json", exclude={"picture", "credits"}),
            page=page or "any",
        )
        pages = list(plan.pages)
        if page:
            pages = [*current.pages]
            pages[page - 1] = _same_place(plan.pages, page, len(current.pages))
        title = current.title if self._wrong_title(plan.title) else plan.title
        changed = current.model_copy(update={"title": title, "pages": pages})
        if any(self._wrong(one) for one in pages) or self._shape(made.kind, pages):
            raise OwnerError(
                "No version came back whose facts and layout hold. If a claim was corrected, "
                "change every page: leave out --page"
            )
        written = [page] if page else range(1, len(pages) + 1)
        return self._keep(made, changed, request, self.provider_name, written=written)

    def _save_edit(self, made: Made, current: Visual) -> None:
        """What the owner changed in the file becomes a version before a model changes it."""
        if self._typed(made, current):
            self.render(made.id)

    def render(self, name: str) -> Made:
        """Draws the file again after the owner changed it. The owner's words aren't refused."""
        made = self.shelf.find(name)
        visual = editable(self.store, self.batch, name)
        problems = [
            f"page {number}: {problem}"
            for number, page in enumerate(visual.pages, start=1)
            for problem in page_problems(page)
        ]
        if problems or not visual.pages:
            raise OwnerError(". ".join(problems) or "It has no pages")
        before = [_said(page) for page in self._last(made).pages]
        written = [n for n, page in enumerate(visual.pages, start=1) if _said(page) not in before]
        return self._keep(made, visual, "", "", written=written)

    def _last(self, made: Made) -> Visual:
        """The newest finished version, without what the owner typed since."""
        path = f"{version_place(self.batch, made.id, made.latest.number)}/{EDITABLE}"
        return Visual.model_validate_json(self.store.read(path) or b"")

    def place_picture(self, name: str, content: bytes, picture: Picture) -> Made:
        made = self.shelf.find(name)
        visual = editable(self.store, self.batch, name)
        if all(page.layout is not Layout.COVER for page in visual.pages):
            raise OwnerError("Only a cover has a place for a picture")
        visual = visual.model_copy(update={"picture": picture})
        return self._keep(made, visual, "", made.latest.words_by, content)

    def _typed(self, made: Made, current: Visual) -> str:
        """All words of the file, if the owner changed it since the last version."""
        path = f"{version_place(self.batch, made.id, made.latest.number)}/{EDITABLE}"
        if self.store.read(path) == _as_file(current):
            return ""
        return "\n".join(words_on(page) for page in current.pages)

    def _ask(
        self,
        prompt: str,
        kind: Kind,
        size: Size,
        keep: Sequence[Page] | None = None,
        change: int | None = None,
        **about: object,
    ) -> Plan:
        def problems(plan: Plan) -> list[str]:
            pages, first = plan.pages, 1
            if keep and change:  # only this one counts
                pages, first = [_same_place(plan.pages, change, len(keep))], change
            found = [] if keep else self._shape(kind, pages)
            if wrong := self._wrong_title(plan.title):
                found.append(f"The title has what nothing supports: {wrong}")
            for number, page in enumerate(pages, start=first):
                found += [f"Page {number}: {problem}" for problem in self._wrong(page)]
            sample = Visual(title=plan.title, kind=kind, size=size, pages=pages)
            for number, texts in draw(sample, self.settings).crowded.items():
                found.append(
                    f"Page {number + first - 1}: too long for its place, so use fewer words: "
                    f"{texts}"
                )
            return found

        samples = {"owners_notes": self.own_words, "claims": list(self.material.claims.values())}
        orders = instructions(
            prompt,
            kind=kind.value,
            size=size.value,
            most_pages=self.settings.most_pages,
            layouts=", ".join(sorted(LAYOUTS[kind])),
            voice=owners_voice(self.store),
            request=about.pop("request", ""),
            page=about.pop("page", ""),
            language=about.pop("language", ""),
        )
        request = Request(orders, Plan, as_material(**about, **samples))
        return without_links(ask(self.provider(), request, problems).data)

    def _shape(self, kind: Kind, pages: Sequence[Page]) -> list[str]:
        if kind is not Kind.CAROUSEL:
            if len(pages) != 1:
                return [f"A {kind.value} is one page, not {len(pages)}"]
            if pages[0].layout not in LAYOUTS[kind]:
                return [f"A {kind.value} can't have the layout {pages[0].layout.value}"]
            return []
        found = []
        if other := {page.layout for page in pages} - LAYOUTS[kind]:
            found.append(f"A carousel can't have these layouts: {sorted(other)}")
        if not 3 <= len(pages) <= self.settings.most_pages:
            found.append(f"A carousel has 3 to {self.settings.most_pages} pages")
        ends = [page.layout for page in pages]
        if ends and (ends[0], ends[-1]) != (Layout.COVER, Layout.CLOSING):
            found.append("A carousel starts with a cover and ends with a closing page")
        return found

    def _unsupported(self, text: str, claim_ids: Sequence[str]) -> list[str]:
        claims = self.material.claims
        cited = [claims[name] for name in claim_ids if name in claims] or (
            [] if claim_ids else list(claims.values())
        )
        support = [f"{claim.text} {claim.quote}" for claim in cited]
        return sorted(unsupported_numbers(text, [*support, self.own_words]))

    def _reported(self, text: str) -> list[str]:
        """Phrases that claim an experience the owner never gave."""
        patterns = load_draft_settings().claims_of_experience.patterns
        return list(invented_experiences(PLACEHOLDER.sub("", text), self.own_words, patterns))

    def _wrong_title(self, title: str) -> list[str]:
        return [*self._unsupported(title, []), *self._reported(title)]

    def _wrong(self, page: Page) -> list[str]:
        """What must hold for a page: its layout, its figures and nothing the owner didn't say."""
        found, words = page_problems(page), words_on(page)
        unknown = [name for name in page.claim_ids if name not in self.material.claims]
        if unknown:
            found.append(f"It cites claims that don't exist: {unknown}")
        support = [
            f"{claim.text} {claim.quote}"
            for name in page.claim_ids
            if (claim := self.material.claims.get(name))
        ]
        extra = unsupported_numbers(words, [*support, self.own_words])
        if page.layout in (Layout.CHART, Layout.FIGURE):
            large = " ".join(item.text for item in page.items)
            extra |= unknown_figures(large, [*support, self.own_words])
        if extra:
            found.append(f"Its cited claims don't have these figures: {sorted(extra)}")
        if page.layout is Layout.CHART and not page.claim_ids and not self.own_words.strip():
            found.append("A chart needs the claims that its numbers come from")
        for said in self._reported(words):
            found.append(f'"{said}" claims an experience the owner never reported')
        return found

    def _checked(self, visual: Visual) -> Visual:
        """Leaves out what is still wrong after the second try. A carousel can lose a page."""
        kept = [page for page in visual.pages if not self._wrong(page)]
        self.left_out = len(visual.pages) - len(kept)
        enough = 3 if visual.kind is Kind.CAROUSEL else 1
        if len(kept) < enough or self._shape(visual.kind, kept):
            raise OwnerError("No version came back whose facts and layout hold. Run it again")
        title = visual.title
        for wrong in self._wrong_title(title):
            title = title.replace(wrong, REMOVED)
        return visual.model_copy(update={"pages": kept, "title": title})

    # The drawing and the files

    def _credit(self, page: Page) -> str:
        claims = [self.material.claims[c] for c in page.claim_ids if c in self.material.claims]
        sources = [self.material.sources[claim.source_id] for claim in claims]
        names = dict.fromkeys(
            source.publisher or source.author
            for source in sources
            if source.kind is not SourceKind.OWNER
        )
        listed = ", ".join(name for name in names if name)
        many = "Sources" if len(names) > 1 else "Source"
        return f"{many}: {listed}" if listed else ""

    def _credits(self, visual: Visual) -> list[str]:
        """What stands at the foot of each page: whose picture it is and whose facts."""
        return [
            " · ".join(filter(None, [picture.credit if picture else "", self._credit(page)]))
            for page in visual.pages
            for picture in [visual.picture if page.layout is Layout.COVER else page.picture]
        ]

    def _draw(self, visual: Visual, picture: bytes) -> Drawn:
        return draw(visual, self.settings, picture)

    def _to_draw(self, made: Made) -> bool:
        """Whether this version gets its pages. A story's words are confirmed first."""
        del made
        return True

    def _more_files(
        self, made: Made, visual: Visual, number: int, files: dict[str, bytes]
    ) -> dict[str, bytes]:
        """What a kind of visual has besides its pages."""
        del made, visual, number, files
        return {}

    def _marks(self, made: Made, visual: Visual, written: Collection[int]) -> dict[str, str]:
        """What each claim said when the words that rest on it were written.

        A page that is only drawn again still says the old thing, so its old mark stays.
        """
        now = {c: fingerprint(claim) for c, claim in self.material.claims.items()}
        before = made.latest.claims if made.versions else {}
        marks: dict[str, str] = {}
        for number, page in enumerate(visual.pages, start=1):
            for claim in page.claim_ids:
                current = now.get(claim, "")
                fresh = claim in now and number in written
                mark = current if fresh else before.get(claim, current)
                if marks.get(claim, current) == current:  # of two uses, the outdated one counts
                    marks[claim] = mark
        return dict(sorted(marks.items()))

    def _keep(
        self,
        made: Made,
        visual: Visual,
        request: str,
        words_by: str,
        new_picture: bytes = b"",
        written: Collection[int] = (),
    ) -> Made:
        """`written` names the pages whose words are new, by number."""
        number = made.latest.number + 1 if made.versions else 1
        picture = new_picture or self._picture(made, visual)
        visual = visual.model_copy(update={"credits": self._credits(visual)})
        drawn = self._draw(visual, picture)
        self.crowded = drawn.crowded
        width, height = self.settings.sizes[visual.size]
        files = {EDITABLE: _as_file(visual)}
        if self._to_draw(made):
            svgs = {f"page-{n}.svg": svg.encode() for n, svg in enumerate(drawn.svgs, start=1)}
            files |= {**svgs, **self._pngs(made, svgs, width, height)}
            files[f"{made.id}.pdf"] = self.printer().pdf(sheet(drawn.svgs, width, height))
        if visual.picture and picture:
            files[visual.picture.file] = picture
        files["about.md"] = self._about(made, visual, words_by, number).encode()
        place = version_place(self.batch, made.id, number)
        files |= self._more_files(made, visual, number, files)
        for name, content in files.items():
            self.store.write(f"{place}/{name}", content)
        self.store.write(f"{place_of(self.batch, made.id)}/{EDITABLE}", files[EDITABLE])
        version = Version(
            number=number,
            made=self.now(),
            request=request,
            words_by=words_by,
            files={name: checksum(content) for name, content in files.items()},
            claims=self._marks(made, visual, written),
            used=[line.model_copy(deep=True) for line in self.used()],
        )
        made.versions.append(version)
        made.title = visual.title
        if made not in self.shelf.visuals:
            self.shelf.visuals.append(made)
        save_shelf(self.store, self.shelf)
        return made

    def _pngs(
        self, made: Made, svgs: dict[str, bytes], width: int, height: int
    ) -> dict[str, bytes]:
        """Takes a page's picture from the last version if its drawing is the same."""
        found: dict[str, bytes] = {}
        if made.versions:
            before = made.latest
            place = version_place(self.batch, made.id, before.number)
            same = {check: name for name, check in before.files.items() if name.endswith(".svg")}
            for name, svg in svgs.items():
                if old := same.get(checksum(svg)):
                    content = self.store.read(f"{place}/{_png(old)}")
                    if content:
                        found[_png(name)] = content
        new = [name for name in svgs if _png(name) not in found]
        sheets = [sheet([svgs[name].decode()], width, height) for name in new]
        if sheets:
            made_now = self.printer().pngs(sheets, width, height)
            found |= {_png(n): png for n, png in zip(new, made_now, strict=True)}
        return {_png(name): found[_png(name)] for name in svgs}

    def _picture(self, made: Made, visual: Visual) -> bytes:
        if not visual.picture or not made.versions:
            return b""
        place = version_place(self.batch, made.id, made.latest.number)
        return self.store.read(f"{place}/{visual.picture.file}") or b""

    def _about(self, made: Made, visual: Visual, words_by: str, number: int) -> str:
        """Where everything in it comes from, and the alt text to paste."""
        who = f"Words by {words_by}, checked by code" if words_by else "Words edited by the owner"
        parts = [
            f"# {visual.title}",
            f"{made.id}, version {number}, made on {self.now():%Y-%m-%d}. {who}. Drawn by code.",
        ]
        if picture := visual.picture:
            parts.append(f"## The picture\n\n{rights_in_words(picture)}")
        for n, page in enumerate(visual.pages, start=1):
            claims = [self.material.claims[c] for c in page.claim_ids if c in self.material.claims]
            links = dict.fromkeys(self.material.sources[c.source_id].url for c in claims)
            listed = "\n".join(f"- {link}" for link in links if link)
            photo = f"Picture: {rights_in_words(page.picture)}\n\n" if page.picture else ""
            parts.append(
                f"## Page {n}\n\nAlt text: {page.alt_text}\n\n{photo}"
                + (f"Rests on:\n\n{listed}" if listed else "Cites no source.")
            )
        return "\n\n".join(parts) + "\n"


def _same_place(pages: Sequence[Page], number: int, of: int) -> Page:
    """The changed page, whether the model sent only that one or all of them."""
    if len(pages) == of:
        return pages[number - 1]
    if len(pages) == 1:
        return pages[0]
    raise OwnerError("The model didn't send that page. Run it again")


def _png(svg_name: str) -> str:
    return re.sub(r"\.svg$", ".png", svg_name)


def _as_file(visual: Visual) -> bytes:
    return f"{visual.model_dump_json(indent=2)}\n".encode()


def rights_in_words(picture: Picture) -> str:
    kinds = {
        Origin.OWN: "The owner's own picture.",
        Origin.LICENSED: "Used under a licence.",
        Origin.AI: "Made with AI.",
    }
    lines = [kinds[picture.origin]]
    for label, value in (
        ("Credit", picture.credit),
        ("From", picture.source_url),
        ("Licence", picture.licence),
        ("Made with", picture.made_with),
        ("Asked for", picture.request),
    ):
        if value:
            lines.append(f"- {label}: {value}")
    return "\n".join(lines)
