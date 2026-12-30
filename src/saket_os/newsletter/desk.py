"""One edition's newsletter: written once, changed a part at a time, and packed for each place.

drafts/<edition>/newsletter/newsletter.md     the master, which the owner may edit
drafts/<edition>/newsletter/my-take.md        what the owner thinks, in their own words
drafts/<edition>/newsletter/newsletter.json   the program's record
drafts/<edition>/newsletter/v2/…              a finished version, which is never changed
"""

import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import datetime

from pydantic import Field

from saket_os.browser import Printer
from saket_os.drafts.book import FOLDER as DRAFTS
from saket_os.drafts.book import Kind, fingerprint
from saket_os.drafts.writing import NEWSLETTERS
from saket_os.errors import OwnerError
from saket_os.evidence import Passage, Record, numbers
from saket_os.newsletter.answers import Issue, PictureIdea, Shows
from saket_os.newsletter.master import (
    CLOSING,
    DEEP_DIVE,
    EMAIL,
    FOR_LINKEDIN,
    MY_TAKE,
    OPENING,
    PERSPECTIVE,
    QUESTION,
    RECOMMENDED,
    TITLE,
    as_file,
    headed,
    heading_of,
    own_words,
    pictures_in,
    read_parts,
    with_picture,
    without_pictures,
)
from saket_os.newsletter.package import PLACES, files_for, pictures
from saket_os.newsletter.writing import IssueWriter, recommended_text
from saket_os.research.answers import Audience, Language
from saket_os.research.writing import address, cited
from saket_os.store import Store, checksum, load, save
from saket_os.visuals.book import Made, is_outdated, load_shelf
from saket_os.visuals.plan import Kind as VisualKind
from saket_os.visuals.settings import VisualSettings

TAKE_NOTE = """# What I think

Write under any heading, in your own words, or tell the program. Rough notes are fine.
A paragraph that starts with > is used word for word. Lines with "Question:" are only there to
help you. Nothing here is published by itself."""
PREVIEW = "-preview.pdf"
LINK = re.compile(r"\]\([^)]*\)")
AUDIENCES = {
    Kind.SUBSTACK: Audience.GENERAL,
    Kind.LINKEDIN_NEWSLETTER: Audience.PROFESSIONALS,
}


class Kept(Record):
    """What the program put in one part, so that the owner's own changes can be told apart."""

    text: str = ""
    passages: list[Passage] = Field(default_factory=list)
    claims: dict[str, str] = Field(default_factory=dict)  # each claim, as it was then
    idea: PictureIdea | None = None
    take: str = ""  # the owner's words that are in it now
    own: list[str] = Field(default_factory=list)  # the paragraphs made from them


class Packed(Record):
    number: int
    made: datetime
    request: str = ""  # private
    files: dict[str, str]  # with their checksums


class Issued(Record):
    batch: str
    parts: dict[str, Kept] = Field(default_factory=dict)
    drawn: list[str] = Field(default_factory=list)  # parts that were given a picture once
    versions: list[Packed] = Field(default_factory=list)


def folder(batch: str) -> str:
    return f"{DRAFTS}/{batch}/newsletter"


# Makes a visual of this kind about this text
type Draws = Callable[[VisualKind, str], Made]


@dataclass
class Desk:
    store: Store
    batch: str
    writer: IssueWriter
    look: VisualSettings
    now: Callable[[], datetime]
    printer: Callable[[], Printer] | None = None  # for previews that open on a phone
    left_alone: list[str] = field(default_factory=list)  # parts the owner changed by hand
    _record: Issued | None = None

    @property
    def home(self) -> str:
        return folder(self.batch)

    @property
    def record(self) -> Issued:
        if self._record is None:
            path = f"{self.home}/newsletter.json"
            self._record = load(self.store, path, Issued) or Issued(batch=self.batch)
        return self._record

    def exists(self) -> bool:
        return self.store.read(f"{self.home}/newsletter.md") is not None

    def parts(self) -> dict[str, str]:
        content = self.store.read(f"{self.home}/newsletter.md")
        if content is None:
            raise OwnerError("There is no newsletter yet. Run `saket newsletter make` first")
        return read_parts(content.decode())

    def takes(self) -> dict[str, str]:
        content = self.store.read(f"{self.home}/my-take.md")
        return read_parts(content.decode()) if content else {}

    def _save(self, parts: dict[str, str]) -> None:
        self.store.write(f"{self.home}/newsletter.md", as_file(parts).encode())
        save(self.store, f"{self.home}/newsletter.json", self.record)

    # The whole issue

    def write(self, developments: Sequence[str], earlier_take: str = "") -> None:
        """Everything except what the owner thinks. Does nothing if there is one already."""
        if self.exists():
            return
        issue = self.writer.issue(developments)
        parts = self._from(issue)
        self._write_questions(parts, issue.questions, earlier_take)
        self._save(parts)

    def _from(self, issue: Issue) -> dict[str, str]:
        told = {f"story-{n}": story for n, story in enumerate(issue.stories, start=1)}
        told[DEEP_DIVE] = issue.deep_dive
        settings = self.writer.settings.newsletter
        parts = {
            EMAIL: _email(issue.subjects, issue.preview),
            TITLE: f"# {issue.title}",
            OPENING: self._keep(OPENING, "", issue.opening),
            f"{OPENING}{FOR_LINKEDIN}": self._keep(
                f"{OPENING}{FOR_LINKEDIN}", "", issue.opening_linkedin
            ),
        }
        for name, part in told.items():
            parts[name] = self._keep(name, part.heading, part.passages)
            if part.picture.kind is not Shows.NONE:
                self.record.parts[name].idea = part.picture
        asked = " ".join(question.strip() for question in issue.questions)
        open_place = f"[Your take: {asked.translate({91: 40, 93: 41})}]"
        parts[PERSPECTIVE] = headed(settings.perspective, [open_place])
        items = recommended_text(issue.recommended, self.writer.material)
        parts[RECOMMENDED] = headed(settings.recommended, items) if items else ""
        parts[CLOSING] = self._keep(CLOSING, "", issue.closing)
        parts[f"{CLOSING}{FOR_LINKEDIN}"] = self._keep(
            f"{CLOSING}{FOR_LINKEDIN}", "", issue.closing_linkedin
        )
        for name in (EMAIL, TITLE, PERSPECTIVE, RECOMMENDED):
            self.record.parts[name] = Kept(text=parts[name])
        for name in (EMAIL, TITLE, RECOMMENDED):
            self.record.parts[name].claims = self._figures_from(parts[name])
        return {name: text for name, text in parts.items() if text}

    def _figures_from(self, text: str) -> dict[str, str]:
        """The claims whose figures this text has: those of the issue, and of pages it links to.

        It cites none itself."""
        claims, sources = self.writer.material.claims, self.writer.material.sources
        told = {claim for part in self.record.parts.values() for claim in part.claims}
        linked = {n for n, source in sources.items() if source.url and address(source.url) in text}
        told |= {name for name, claim in claims.items() if claim.source_id in linked}
        figures = {figure for figure in numbers(LINK.sub("]", text)) if len(figure) > 1}
        return {
            name: fingerprint(claims[name])
            for name in sorted(told & set(claims))
            if figures & numbers(f"{claims[name].text} {claims[name].quote}")
        }

    def _keep(self, name: str, heading: str, passages: Sequence[Passage]) -> str:
        """The part's text, with the links of its claims."""
        material = self.writer.material
        paragraphs = [cited(passage, material, show_ids=False) for passage in passages]
        text = headed(heading, paragraphs) if heading else "\n\n".join(paragraphs)
        used = dict.fromkeys(claim for passage in passages for claim in passage.claim_ids)
        before = self.record.parts.get(name, Kept())
        self.record.parts[name] = Kept(
            text=text,
            passages=list(passages),
            claims={claim: fingerprint(material.claims[claim]) for claim in used},
            idea=before.idea,
            take=before.take,
            own=before.own,
        )
        return text

    # What the owner thinks

    def _write_questions(
        self, parts: dict[str, str], questions: Sequence[str], earlier: str
    ) -> None:
        if self.takes():
            return
        asked = "\n".join(f"{QUESTION} {' '.join(q.split())}" for q in questions)
        settings = self.writer.settings.newsletter
        blocks = {PERSPECTIVE: "\n\n".join(filter(None, [asked, earlier]))}
        tellable = (n for n in parts if n.startswith("story-") or n in (OPENING, DEEP_DIVE))
        blocks |= dict.fromkeys(tellable, "")
        headings = {PERSPECTIVE: settings.perspective, OPENING: "At the start"}
        self._save_takes(
            {
                name: headed(headings.get(name) or heading_of(parts[name]), [text] if text else [])
                for name, text in blocks.items()
            }
        )

    def _save_takes(self, takes: dict[str, str]) -> None:
        self.store.write(f"{self.home}/my-take.md", as_file(takes, TAKE_NOTE).encode())

    def say(self, words: str, part: str = PERSPECTIVE, exact: bool = False) -> None:
        """Adds the owner's words to my-take.md, exactly as they are."""
        parts, takes = self.parts(), self.takes()
        if part not in parts or part in (EMAIL, TITLE, RECOMMENDED):
            raise OwnerError(f"Your words can go in: {', '.join(self.places_for_words())}")
        words = words.strip()
        if not words:
            raise OwnerError("Say what you think")
        if exact:
            words = "\n".join(f"> {row}".rstrip() for row in words.splitlines())
        now = takes.get(part) or headed(heading_of(parts[part]) or part, [])
        self._save_takes({**takes, part: f"{now}\n\n{words}"})

    def places_for_words(self) -> list[str]:
        unfit = (EMAIL, TITLE, RECOMMENDED)
        return [n for n in self.parts() if n not in unfit and not n.endswith(FOR_LINKEDIN)]

    def use_takes(self) -> list[str]:
        """Puts what is new in my-take.md into the newsletter. Returns the parts that changed."""
        parts = self.parts()
        said = {}
        for name, text in self.takes().items():
            words = own_words(text)
            kept = self.record.parts.setdefault(name, Kept())
            if words and words != kept.take and name in parts:
                if self._own_place_changed(name, parts[name]):
                    self.left_alone.append(name)
                else:
                    said[name] = words
        if not said:
            return []
        now = {name: without_pictures(parts[name]) for name in said}
        for name, paragraphs in self.writer.own_parts(said, now).items():
            self._place_own(parts, name, said[name], paragraphs)
        self._save(parts)
        return list(said)

    def _own_place_changed(self, name: str, text: str) -> bool:
        """Whether the owner rewrote by hand what their words would replace."""
        kept = self.record.parts[name]
        if name == PERSPECTIVE:
            return without_pictures(text) != kept.text
        return any(paragraph not in text for paragraph in kept.own)

    def _place_own(
        self, parts: dict[str, str], name: str, words: str, paragraphs: Sequence[str]
    ) -> None:
        kept = self.record.parts[name]
        if name == PERSPECTIVE:
            drawn = pictures_in(parts[name])
            kept.text = headed(heading_of(parts[name]), paragraphs)
            parts[name] = with_picture(kept.text, drawn[0]) if drawn else kept.text
            kept.own = list(paragraphs)
        else:
            own = [f"{MY_TAKE}{paragraphs[0]}", *paragraphs[1:]]
            places = [name, f"{name}{FOR_LINKEDIN}"] if name == OPENING else [name]
            for place in places:
                if place in parts:
                    blocks = [b for b in parts[place].split("\n\n") if b not in kept.own]
                    parts[place] = "\n\n".join([*blocks, *own])
            kept.own = own
        kept.take = words

    # One part

    def revise(self, name: str, request: str) -> None:
        """Changes one part as asked. Every other part stays exactly as it is."""
        parts = self.parts()
        if name not in parts:
            raise OwnerError(f"The parts are: {', '.join(parts)}")
        if not request.strip():
            raise OwnerError("Say what to change")
        kept = self.record.parts.setdefault(name, Kept())
        rest = "\n\n".join(text for other, text in parts.items() if other != name)
        text = without_pictures(parts[name])
        drawn = pictures_in(parts[name])
        self.writer.notes = f"{request}\n{self._typed(name, text)}"
        if name == PERSPECTIVE:
            self._revise_perspective(parts, request)
        elif name == EMAIL:
            words = self.writer.email(request, text, rest)
            parts[name] = kept.text = _email(words.subjects, words.preview)
            kept.claims = self._figures_from(kept.text)
        elif name == RECOMMENDED:
            items = recommended_text(self.writer.recommended(request, text), self.writer.material)
            parts[name] = kept.text = headed(heading_of(text), items)
            kept.claims = self._figures_from(kept.text)
        else:
            blocks = text.split("\n\n")
            own = [block for block in blocks if block in kept.own]
            theirs = "\n\n".join(block for block in blocks if block not in own)
            answer = self.writer.part(request, theirs, kept.passages, rest)
            if name == TITLE:
                parts[name] = kept.text = f"# {answer.heading.strip() or heading_of(text)}"
                kept.claims = self._figures_from(kept.text)
            else:
                heading = heading_of(text) and (answer.heading.strip() or heading_of(text))
                changed = self._keep(name, heading, answer.passages)
                parts[name] = "\n\n".join([changed, *own])
        if drawn:
            parts[name] = with_picture(parts[name], drawn[0])
        self._save(parts)

    def _typed(self, name: str, text: str) -> str:
        """What the owner wrote in the part by hand. A model's sentence isn't theirs."""
        kept = self.record.parts.get(name, Kept())
        for block in [*kept.text.split("\n\n"), *kept.own]:
            text = text.replace(block, "") if block.strip() else text
        for passage in kept.passages:
            text = text.replace(passage.text.strip(), "")
        return text.strip()

    def _revise_perspective(self, parts: dict[str, str], request: str) -> None:
        kept, text = self.record.parts[PERSPECTIVE], without_pictures(parts[PERSPECTIVE])
        said = "\n\n".join(filter(None, [kept.take, self._typed(PERSPECTIVE, text)]))
        if not said:
            raise OwnerError(
                "This part is yours alone. Say what you think: `saket newsletter take`"
            )
        own = self.writer.own_parts({PERSPECTIVE: said}, {PERSPECTIVE: text}, request)
        self._place_own(parts, PERSPECTIVE, kept.take, own[PERSPECTIVE])

    # Pictures

    def illustrate(self, name: str, kind: VisualKind, shows: str, draws: Draws) -> Made:
        parts = self.parts()
        if name not in parts or name == EMAIL:
            raise OwnerError(f"The parts are: {', '.join(p for p in parts if p != EMAIL)}")
        text = without_pictures(parts[name])
        if name == TITLE:
            headings = [heading_of(t) for n, t in parts.items() if n.startswith("story-")]
            text = "\n".join([text, parts.get(OPENING, ""), *headings])
        made = draws(kind, f"{text}\n\nWhat to show: {shows}" if shows else text)
        self.record.drawn.append(name)
        parts[name] = with_picture(parts[name], made.id)
        self._save(parts)
        return made

    def wanted_pictures(self) -> list[tuple[str, VisualKind, str]]:
        """The cover and what the writer suggested, without what was drawn or removed before."""
        parts, ideas = self.parts(), self.record.parts
        order = [DEEP_DIVE, *(name for name in parts if name.startswith("story-"))]
        found = [
            (name, VisualKind(idea.kind.value), idea.shows)
            for name in order
            if name in parts and name in ideas and (idea := ideas[name].idea)
        ][: self.writer.settings.newsletter.pictures]
        wanted = [(TITLE, VisualKind.COVER, ""), *found]
        return [
            one
            for one in wanted
            if one[0] in parts
            and one[0] not in self.record.drawn
            and not pictures_in(parts[one[0]])
        ]

    # The package

    def edited_since(self) -> list[str]:
        """Finished files that the owner changed by hand. Their text isn't in the master."""
        if not self.record.versions:
            return []
        last = self.record.versions[-1]
        return [
            f"v{last.number}/{name}"
            for name, check in last.files.items()
            if (content := self.store.read(f"{self.home}/v{last.number}/{name}")) is not None
            and checksum(content) != check
        ]

    def pack(self, request: str = "") -> Packed:
        """A new finished version of the master as it is now, or the last one if nothing changed."""
        parts = self.parts()
        shown = pictures(self.store, self.batch, parts)
        files = files_for(parts, shown, self.look)
        files["newsletter.md"] = self.store.read(f"{self.home}/newsletter.md") or b""
        checks = {name: checksum(content) for name, content in sorted(files.items())}
        versions = self.record.versions
        if versions and versions[-1].files == checks and self._in_book(versions[-1].number):
            return versions[-1]
        number = versions[-1].number + 1 if versions else 1
        for name, content in files.items():
            self.store.write(f"{self.home}/v{number}/{name}", content)
        if self.printer:  # not among the checksums: the same page never prints to the same bytes
            for place in PLACES.values():
                page = files[f"{place}-preview.html"].decode()
                pdf = self.printer().pdf(page)
                self.store.write(f"{self.home}/v{number}/{place}{PREVIEW}", pdf)
        passages, claims = self._evidence(parts, [picture.made for picture in shown.values()])
        for kind in PLACES:
            name = f"v{number}/{PLACES[kind]}.md"
            self.writer.save_version(
                kind.value.replace("_", "-"),
                kind,
                heading_of(parts[TITLE]),
                AUDIENCES[kind],
                Language.ENGLISH,
                passages,
                files[f"{PLACES[kind]}.md"].decode(),
                file=f"newsletter/{name}",
                seen=claims,
            )
        packed = Packed(number=number, made=self.now(), request=request, files=checks)
        versions.append(packed)
        save(self.store, f"{self.home}/newsletter.json", self.record)
        return packed

    def _in_book(self, number: int) -> bool:
        files = {d.latest.file for d in self.writer.book.drafts if d.kind in NEWSLETTERS}
        return files == {f"newsletter/v{number}/{name}.md" for name in PLACES.values()}

    def _evidence(
        self, parts: dict[str, str], visuals: Sequence[Made]
    ) -> tuple[list[Passage], dict[str, str]]:
        """What the issue rests on. If two uses saw a claim differently, the outdated one counts."""
        kept = [self.record.parts[name] for name in parts if name in self.record.parts]
        passages = [passage for part in kept for passage in part.passages]
        current = {name: fingerprint(claim) for name, claim in self.writer.material.claims.items()}
        claims: dict[str, str] = {}
        for seen in [*(part.claims for part in kept), *(made.latest.claims for made in visuals)]:
            for name, mark in seen.items():
                if name not in claims or mark != current.get(name):
                    claims[name] = mark
        return passages, claims

    def outdated(self) -> list[str]:
        """Parts and pictures with a fact that was corrected or withdrawn since."""
        claims, parts = dict(self.writer.material.claims), self.parts()
        current = {name: fingerprint(claim) for name, claim in claims.items()}
        shown = {drawn for text in parts.values() for drawn in pictures_in(text)}
        visuals = load_shelf(self.store, self.batch).visuals
        return [
            *(
                name
                for name in parts
                if name in self.record.parts
                and any(
                    current.get(c) != seen for c, seen in self.record.parts[name].claims.items()
                )
            ),
            *(made.id for made in visuals if made.id in shown and is_outdated(made, claims)),
        ]


def _email(subjects: Sequence[str], preview: str) -> str:
    first, *others = [" ".join(subject.split()) for subject in subjects]
    lines = [f"Subject: {first}", f"Preview: {' '.join(preview.split())}"]
    return "\n".join([*lines, *(f"Another subject: {other}" for other in others)])
