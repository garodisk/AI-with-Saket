"""Asks for drafts, checks them and saves each version."""

import re
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime

from pydantic import BaseModel

from saket_os.asking import ask, instructions
from saket_os.drafts.book import (
    FOLDER,
    Book,
    Draft,
    Kind,
    Version,
    fingerprint,
    read_text,
    save_book,
)
from saket_os.drafts.settings import DraftSettings
from saket_os.errors import OwnerError
from saket_os.evidence import (
    Passage,
    Record,
    as_material,
    loose_figures,
    loose_texts,
    passage_problems,
    rewritten,
    without_links,
    without_loose_figures,
)
from saket_os.preferences import owners_voice
from saket_os.providers import Provider, Request
from saket_os.research.answers import Audience, Idea, Language
from saket_os.research.writing import Material, cited, words
from saket_os.store import Store, checksum

SAMPLES = "voice/samples.md"
X_LINK = 23
NOT_REPORTED = "[you didn't say this happened]"
PLACEHOLDER = re.compile(r"\[Your take:[^\]]*\]")


class Piece(Record):
    title: str
    audience: Audience
    passages: list[Passage]


class Pieces(Record):
    pieces: list[Piece]


class Script(Record):
    title: str
    hooks: list[str]
    best_hooks: list[str]
    outcome: str
    passages: list[Passage]
    show_on_screen: str
    question: str


ANGLES = {
    Kind.SUBSTACK: (
        "Substack",
        "Write for curious general readers. Open with a short personal introduction left as "
        "[Your take: ...], and close by inviting a reply.",
    ),
    Kind.LINKEDIN_NEWSLETTER: (
        "LinkedIn",
        "Open with what this means at work. Give practical consequences, and close with a "
        "question that professionals would discuss.",
    ),
}


def x_length(text: str) -> int:
    """How X counts: most Latin text is 1 each, other scripts and emoji are 2, and a link is 23."""
    return sum(
        1 if ord(letter) < 0x1100 or 0x2000 <= ord(letter) <= 0x201F else 2
        for letter in re.sub(r"https?://\S+", "x" * X_LINK, text)
    )


def _experiences(patterns: Sequence[str], text: str) -> list[str]:
    found = (re.finditer(pattern, text, re.IGNORECASE) for pattern in patterns)
    return [match[0] for matches in found for match in matches]


def _telling(phrase: str) -> set[str]:
    """The words that say what happened, without the ones any such phrase has."""
    small = {"i", "we", "ve", "have", "just", "recently", "personally", "when", "my", "a", "me"}
    return set(re.findall(r"[a-z]+", phrase.casefold())) - small


def invented_experiences(text: str, own_words: str, patterns: Sequence[str]) -> list[str]:
    """Phrases such as "I tested" that nothing in the person's own words supports."""
    # They may have said "I tried it". Then the text may say "tried" too, but not "built".
    reported = {word for said in _experiences(patterns, own_words) for word in _telling(said)}
    return [said for said in _experiences(patterns, text) if not _telling(said) <= reported]


@dataclass
class DraftWriter:
    provider: Provider
    store: Store
    settings: DraftSettings
    material: Material
    book: Book
    now: Callable[[], datetime]
    notes: str = ""  # the owner's own words
    dropped: int = 0  # paragraphs left out because a check failed twice

    # What must hold for any draft

    def _invented(self, text: str) -> list[str]:
        patterns = self.settings.claims_of_experience.patterns
        return invented_experiences(PLACEHOLDER.sub("", text), self.notes, patterns)

    def _experience(self, texts: Iterable[str]) -> list[str]:
        return [
            f'"{said}" claims an experience the owner never reported'
            for text in texts
            for said in self._invented(text)
        ]

    def _without_experiences(self, text: str) -> str:
        """For titles, hooks and questions. A paragraph is dropped as a whole instead."""
        for said in self._invented(text):
            text = text.replace(said, NOT_REPORTED)
        return text

    def _wrong(self, passages: Sequence[Passage]) -> list[str]:
        return passage_problems(passages, self.material.claims) + self._experience(
            p.text for p in passages
        )

    def _kept(self, passages: Sequence[Passage]) -> list[Passage]:
        return [p for p in passages if p.text.strip() and not self._wrong([p])]

    def _length(self, kind: Kind, passages: Sequence[Passage]) -> list[str]:
        text = " ".join(passage.text for passage in passages)
        if kind is Kind.X_POST:
            limit, length = self.settings.x_posts.max_characters, x_length(text)
            return [f"It has {length} characters. The limit is {limit}"] if length > limit else []
        most, length = self._words(kind)[1], words(text)
        return [f"It has {length} words. The limit is {most}"] if length > most else []

    def _words(self, kind: Kind) -> tuple[int, int]:
        chosen = {
            Kind.SUBSTACK: self.settings.substack,
            Kind.LINKEDIN_NEWSLETTER: self.settings.linkedin_newsletter,
            Kind.LINKEDIN_POST: self.settings.linkedin_posts,
            Kind.VIDEO_SCRIPT: self.settings.video_script,
        }
        return chosen[kind].words

    def limits(self, kind: Kind) -> str:
        if kind is Kind.X_POST:
            return f"at most {self.settings.x_posts.max_characters} characters"
        least, most = self._words(kind)
        return f"between {least} and {most} words"

    def _material(self, **more: object) -> str:
        samples = self.store.read(SAMPLES)
        return as_material(
            claims=list(self.material.claims.values()),
            examples_of_the_owners_writing=samples.decode()[:8000] if samples else "",
            owners_notes=self.notes,
            **more,
        )

    def _ask[Output: BaseModel](
        self,
        prompt: str,
        output: type[Output],
        problems: Callable[[Output], list[str]],
        evidence: str,
        **values: object,
    ) -> Output:
        claims = self.material.claims

        def all_problems(answer: Output) -> list[str]:
            loose = sorted(loose_figures(answer, claims))
            found = problems(answer) + self._experience(loose_texts(answer.model_dump(mode="json")))
            if loose:
                found.append(f"No claim has these figures: {loose}. Remove them everywhere")
            return found

        orders = instructions(prompt, voice=owners_voice(self.store), **values)
        request = Request(orders, output, evidence)
        answer = without_links(ask(self.provider, request, all_problems).data)
        return rewritten(without_loose_figures(answer, claims), self._without_experiences)

    # The pieces

    def newsletter(self, kind: Kind, base: str) -> None:
        if self.has(kind.value.replace("_", "-")):
            return
        place, angle = ANGLES[kind]
        least, most = self._words(kind)
        piece = self._ask(
            "draft_newsletter",
            Piece,
            lambda p: self._wrong(p.passages) + self._length(kind, p.passages),
            self._material(edition_newsletter=base),
            place=place,
            angle=angle,
            least=least,
            most=most,
        )
        self.add(kind.value.replace("_", "-"), kind, piece)

    def posts(self, kind: Kind, ideas: Sequence[Idea]) -> int:
        """Adds what is missing up to the wanted number, and returns how many there are."""
        linkedin = kind is Kind.LINKEDIN_POST
        count = self.settings.linkedin_posts.count if linkedin else self.settings.x_posts.count
        prefix = "linkedin" if linkedin else "x"
        have = [d for d in self.book.drafts if d.kind is kind]
        missing = count - len(have)
        if missing <= 0:
            return len(have)

        def problems(answer: Pieces) -> list[str]:
            found = [
                f"Post {number}: {problem}"
                for number, piece in enumerate(answer.pieces, start=1)
                for problem in self._wrong(piece.passages) + self._length(kind, piece.passages)
            ]
            if len(answer.pieces) < missing:
                found.append(f"There are {len(answer.pieces)} posts. {missing} were asked for")
            return found

        least, most = (0, 0) if kind is Kind.X_POST else self._words(kind)
        answer = self._ask(
            "draft_linkedin_posts" if linkedin else "draft_x_posts",
            Pieces,
            problems,
            self._material(
                ideas=[idea.model_dump(mode="json") for idea in ideas],
                already_written=[d.title for d in have],
            ),
            count=missing,
            **(
                {"least": least, "most": most}
                if linkedin
                else {"characters": self.settings.x_posts.max_characters}
            ),
        )
        number = len(have)
        for piece in answer.pieces[:missing]:
            kept = self._kept(piece.passages)
            # A post that lost its facts, or is still too long, isn't worth offering.
            if not any(p.claim_ids for p in kept) or self._length(kind, kept):
                continue
            number += 1
            self.add(f"{prefix}-{number}", kind, piece)
        return number

    def script(
        self, name: str, idea: dict[str, object], language: Language, audience: Audience
    ) -> None:
        least, most = self.settings.video_script.words
        hooks = self.settings.video_script.hooks

        def problems(script: Script) -> list[str]:
            found = self._wrong(script.passages) + self._length(Kind.VIDEO_SCRIPT, script.passages)
            if len(set(script.hooks)) != hooks:
                found.append(f"There must be {hooks} different hooks")
            if len(script.best_hooks) != 2 or not set(script.best_hooks) <= set(script.hooks):
                found.append("The two best hooks must be copied from the list of hooks")
            return found

        script = self._ask(
            "draft_script",
            Script,
            problems,
            self._material(idea=idea),
            language=language.value,
            hooks=hooks,
            least=least,
            most=most,
        )
        passages = self._kept(script.passages)
        listed = "\n".join(
            f"- {hook}{' (recommended)' if hook in script.best_hooks else ''}"
            for hook in script.hooks
            if NOT_REPORTED not in hook
        )
        if not passages:
            raise OwnerError("Nothing in the script could be supported. Run it again")
        around = (
            f"# {script.title}\n\n**For the viewer:** {script.outcome}\n\n"
            f"## First lines to choose from\n\n{listed}\n\n"
            f"## Show on screen\n\n{script.show_on_screen}\n\n## Say\n\n"
        )
        spoken = "\n\n".join(passage.text for passage in passages)
        text = f"{around}{spoken}\n\n{script.question}\n"
        self._save(name, Kind.VIDEO_SCRIPT, script.title, audience, language, passages, text)

    def revise(self, name: str, request: str) -> Draft:
        """A new version of what the file says now, which may include the owner's own edits."""
        draft = self.book.find(name)
        if draft.kind is Kind.VIDEO_SCRIPT:
            raise OwnerError("Edit a script's file directly, or make the script again")
        current = read_text(self.store, self.book, draft)
        # Only what the owner changed in the file counts as their words, not what a model wrote.
        edits = PLACEHOLDER.sub("", current).replace(draft.title, "")
        for passage in draft.latest.passages:
            edits = edits.replace(passage.text.strip(), "")
        self.notes = f"{self.notes}\n{request}\n{edits}"
        piece = self._ask(
            "draft_revise",
            Piece,
            lambda p: self._wrong(p.passages) + self._length(draft.kind, p.passages),
            self._material(
                draft=current,
                paragraphs=[p.model_dump() for p in draft.latest.passages],
            ),
            request=request,
            limits=self.limits(draft.kind),
        )
        self.add(name, draft.kind, piece, draft.language)
        return self.book.find(name)

    # Saving

    def has(self, name: str) -> bool:
        return any(draft.id == name for draft in self.book.drafts)

    def add(
        self, name: str, kind: Kind, piece: Piece, language: Language = Language.ENGLISH
    ) -> None:
        passages = self._kept(piece.passages)
        self.dropped += len(piece.passages) - len(passages)
        if not passages:
            raise OwnerError(f"Nothing in draft {name} could be supported. Run it again")
        text = as_file(kind, piece.title, passages, self.material)
        self._save(name, kind, piece.title, piece.audience, language, passages, text)

    def _save(
        self,
        name: str,
        kind: Kind,
        title: str,
        audience: Audience,
        language: Language,
        passages: list[Passage],
        text: str,
    ) -> None:
        earlier = next((d for d in self.book.drafts if d.id == name), None)
        number = earlier.latest.number + 1 if earlier else 1
        file = f"{name}-v{number}.{'txt' if kind in PLAIN else 'md'}"
        self.store.write(f"{FOLDER}/{self.book.batch}/{file}", text.encode())
        used = dict.fromkeys(c for passage in passages for c in passage.claim_ids)
        version = Version(
            number=number,
            file=file,
            checksum=checksum(text.encode()),
            made=self.now(),
            passages=passages,
            claims={c: fingerprint(self.material.claims[c]) for c in used},
        )
        if earlier:
            earlier.versions.append(version)
            earlier.title, earlier.audience = title, audience
        else:
            self.book.drafts.append(
                Draft(
                    id=name,
                    kind=kind,
                    title=title,
                    audience=audience,
                    language=language,
                    versions=[version],
                )
            )
        save_book(self.store, self.book)
        overview = overview_file(self.book, self.material).encode()
        self.store.write(f"{FOLDER}/{self.book.batch}/overview.md", overview)


PLAIN = {Kind.LINKEDIN_POST, Kind.X_POST}


def as_file(kind: Kind, title: str, passages: Sequence[Passage], material: Material) -> str:
    if kind in PLAIN:
        text = "\n\n".join(passage.text.strip() for passage in passages)
        addresses = _addresses(passages, material)
        if kind is Kind.LINKEDIN_POST and addresses:
            text += "\n\nSources:\n" + "\n".join(addresses)
        return text + "\n"
    body = "\n\n".join(cited(passage, material, show_ids=False) for passage in passages)
    return f"# {title}\n\n{body}\n"


def _addresses(passages: Sequence[Passage], material: Material) -> list[str]:
    claims = [material.claims[c] for passage in passages for c in passage.claim_ids]
    links = (material.sources[claim.source_id].url for claim in claims)
    return list(dict.fromkeys(link for link in links if link))  # the owner's own words have none


def overview_file(book: Book, material: Material) -> str:
    parts = [f"# Drafts for {book.batch}", "Nothing here is published. Edit any file you like."]
    for draft in book.drafts:
        held = [p for p in draft.latest.passages if set(p.claim_ids) <= set(material.claims)]
        links = "\n".join(f"- {address}" for address in _addresses(held, material))
        parts += [
            f"## {draft.id}: {draft.title}",
            f"{draft.kind.value}, for {draft.audience.value}, in {draft.language.value}. "
            f"File: `{draft.latest.file}`",
            f"Rests on:\n\n{links}" if links else "Rests on your own words only.",
        ]
        uncited = [p.text for p in draft.latest.passages if not p.claim_ids]
        if uncited:
            listed = "\n".join(f"- {' '.join(text.split())}" for text in uncited)
            parts.append(
                f"No source is given for these paragraphs, so read them closely:\n\n{listed}"
            )
    return "\n\n".join(parts) + "\n"
