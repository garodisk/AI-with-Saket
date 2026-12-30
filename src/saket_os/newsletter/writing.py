"""Asks for the newsletter's words and checks them. An opinion comes only from the owner."""

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from saket_os.drafts.writing import NOT_REPORTED, DraftWriter, invented_experiences
from saket_os.errors import OwnerError
from saket_os.evidence import (
    REMOVED,
    Passage,
    SourceKind,
    is_quoted,
    normalized,
    unsupported_numbers,
)
from saket_os.newsletter.answers import (
    EmailWords,
    Issue,
    OwnParagraph,
    OwnPart,
    OwnParts,
    PartText,
    Recommended,
    RecommendedList,
    Told,
    Worth,
)
from saket_os.newsletter.master import paragraphs_of
from saket_os.research.writing import Material, address, words

SAID = re.compile(r"[\"\u201c][^\"\u201c\u201d]*[\"\u201d]")
GROUPS = {
    Worth.ARTICLE: "Articles",
    Worth.PAPER: "Papers",
    Worth.TOOL: "Tools",
    Worth.REPOSITORY: "Repositories",
}


@dataclass
class IssueWriter(DraftWriter):
    """Like the writer of any draft, and stricter about opinions."""

    def _wrong(self, passages: Sequence[Passage]) -> list[str]:
        patterns = self.settings.claims_of_opinion.patterns
        texts = [SAID.sub("", passage.text) for passage in passages]
        opinions = [o for text in texts for o in invented_experiences(text, self.notes, patterns)]
        return super()._wrong(passages) + [
            f'"{said}" gives an opinion in the author\'s name, who never gave it'
            for said in opinions
        ]

    def _sources(self) -> list[dict[str, str]]:
        return [
            {"id": s.id, "title": s.title, "publisher": s.publisher, "kind": s.kind.value}
            for s in self.material.used
            if s.url
        ]

    def _bad_picks(self, items: Sequence[Recommended]) -> list[str]:
        known = {source["id"] for source in self._sources()}
        unknown = [item.source_id for item in items if item.source_id not in known]
        return [f"These sources don't exist: {unknown}"] if unknown else []

    def issue(self, developments: Sequence[str]) -> Issue:
        limits = self.settings.newsletter
        least, most = limits.words

        def problems(issue: Issue) -> list[str]:
            told = [*issue.stories, issue.deep_dive]
            passages = [p for part in told for p in part.passages]
            ends = [
                *issue.opening,
                *issue.opening_linkedin,
                *issue.closing,
                *issue.closing_linkedin,
            ]
            found = self._wrong([*passages, *ends]) + self._bad_picks(issue.recommended)
            if not 1 <= len(issue.stories) <= limits.stories:
                found.append(f"It has {len(issue.stories)} stories, not 1 to {limits.stories}")
            if not issue.subjects or not issue.preview.strip():
                found.append("It needs subject lines and a preview")
            length = words(" ".join(p.text for p in [*passages, *issue.opening, *issue.closing]))
            if length > most:
                found.append(f"It has {length} words. The limit is {most}")
            return found

        issue = self._ask(
            "newsletter_issue",
            Issue,
            problems,
            self._material(sources=self._sources(), the_weeks_main_developments=list(developments)),
            least=least,
            most=most,
            stories=limits.stories,
        )
        stories = [kept for story in issue.stories if (kept := self._told(story))]
        deep_dive = self._told(issue.deep_dive)
        if not stories or deep_dive is None:
            raise OwnerError("Too little of the newsletter could be supported. Run it again")
        return issue.model_copy(
            update={
                "stories": stories[: limits.stories],
                "deep_dive": deep_dive,
                "opening": self._counted(issue.opening),
                "opening_linkedin": self._counted(issue.opening_linkedin),
                "closing": self._counted(issue.closing),
                "closing_linkedin": self._counted(issue.closing_linkedin),
                "recommended": [i for i in issue.recommended if not self._bad_picks([i])],
            }
        )

    def _counted(self, passages: Sequence[Passage]) -> list[Passage]:
        kept = self._kept(passages)
        self.dropped += len(passages) - len(kept)
        return kept

    def _told(self, part: Told) -> Told | None:
        """The part with what holds of it. One without any fact left isn't worth telling."""
        kept = self._counted(part.passages)
        if not any(passage.claim_ids for passage in kept):
            return None
        return part.model_copy(update={"passages": kept})

    # One part

    def part(self, request: str, text: str, passages: Sequence[Passage], rest: str) -> PartText:
        def problems(answer: PartText) -> list[str]:
            return self._wrong(answer.passages)

        answer = self._ask(
            "newsletter_part",
            PartText,
            problems,
            self._material(
                part=text, paragraphs=[p.model_dump() for p in passages], the_other_parts=rest
            ),
            request=request,
        )
        kept = self._counted(answer.passages)
        if answer.passages and not kept:
            raise OwnerError("Nothing in the new text could be supported. The part stays as it was")
        return answer.model_copy(update={"passages": kept})

    def email(self, request: str, text: str, rest: str) -> EmailWords:
        def problems(answer: EmailWords) -> list[str]:
            complete = answer.subjects and answer.preview.strip()
            return [] if complete else ["It needs at least one subject line and a preview"]

        evidence = self._material(part=text, the_other_parts=rest)
        answer = self._ask("newsletter_part", EmailWords, problems, evidence, request=request)
        if not answer.subjects:
            raise OwnerError("No subject line came back. Run it again")
        return answer

    def recommended(self, request: str, text: str) -> list[Recommended]:
        answer = self._ask(
            "newsletter_part",
            RecommendedList,
            lambda found: self._bad_picks(found.items),
            self._material(part=text, sources=self._sources()),
            request=request,
        )
        kept = [item for item in answer.items if not self._bad_picks([item])]
        if not kept:
            raise OwnerError("No known source came back. The part stays as it was")
        return kept

    # What the owner thinks

    def own_parts(
        self, said: Mapping[str, str], now: Mapping[str, str], request: str = ""
    ) -> dict[str, list[str]]:
        """Finished paragraphs for each part, or the owner's own words if a check fails twice."""
        plain = {name: paragraphs_of(text) for name, text in said.items()}
        ready = {
            name: [text for text, _ in paragraphs]
            for name, paragraphs in plain.items()
            if all(exact for _, exact in paragraphs) and not request
        }
        open_parts = {name: text for name, text in said.items() if name not in ready}
        if not open_parts:
            return ready
        exact = {name: [t for t, e in plain[name] if e] for name in open_parts}
        self.notes = "\n".join([self.notes, *open_parts.values()])

        def wrong(part: OwnPart) -> list[str]:
            own = open_parts.get(part.part)
            if own is None:
                return ["It isn't one of the parts"]
            return self._not_theirs(part.paragraphs, own, exact[part.part])

        def problems(answer: OwnParts) -> list[str]:
            missing = sorted(set(open_parts) - {part.part for part in answer.parts})
            found = [f"{part.part}: {problem}" for part in answer.parts for problem in wrong(part)]
            return [*found, *(f"{name} is missing" for name in missing)]

        answer = self._ask(
            "newsletter_take",
            OwnParts,
            problems,
            self._material(
                the_authors_text=open_parts,
                word_for_word=exact,
                the_part_now={name: now.get(name, "") for name in open_parts},
            ),
            request=f"The author also asks: {request}" if request else "",
        )
        good = {
            part.part: [paragraph.text.strip() for paragraph in part.paragraphs]
            for part in answer.parts
            if not wrong(part)
        }
        if request and not good:
            raise OwnerError("No version came back that says only what you said. Yours stays")
        theirs = {name: [text for text, _ in plain[name]] for name in open_parts}
        return ready | {name: good.get(name) or theirs[name] for name in open_parts}

    def _not_theirs(
        self, paragraphs: Sequence[OwnParagraph], own: str, exact: Sequence[str]
    ) -> list[str]:
        found = []
        if not any(paragraph.text.strip() for paragraph in paragraphs):
            found.append("It has no text")
        for number, paragraph in enumerate(paragraphs, start=1):
            strange = [w for w in paragraph.own_words if not is_quoted(w, own)]
            if strange or not paragraph.own_words:
                found.append(f"Paragraph {number} rests on words that the author didn't write")
            if REMOVED in paragraph.text or NOT_REPORTED in paragraph.text:
                found.append(f"Paragraph {number} says something the author didn't")
            quotes = QUOTED.findall(paragraph.text)
            if strange := [q for q in quotes if normalized(q).strip(" .,") not in normalized(own)]:
                found.append(f"Paragraph {number} quotes what the author didn't write: {strange}")
            if extra := unsupported_numbers(paragraph.text, [own]):
                found.append(f"Paragraph {number} has figures the author didn't give: {extra}")
        together = normalized(" ".join(paragraph.text for paragraph in paragraphs))
        if any(normalized(text) not in together for text in exact):
            found.append("A paragraph that must stay word for word was changed")
        return found


def recommended_text(items: Sequence[Recommended], material: Material) -> list[str]:
    """A list for each kind, with links from the evidence."""
    blocks = []
    for kind, name in GROUPS.items():
        lines = []
        for item in items:
            if item.kind is kind:
                source = material.sources[item.source_id]
                title = re.sub(r"[\[\]\n]", " ", source.title).strip()
                by = f", {source.publisher}" if source.publisher else ""
                lines.append(f"- [{title}]({address(source.url)}){by}. {item.why.strip()}")
        if lines:
            blocks += [f"**{name}**", "\n".join(dict.fromkeys(lines))]
    return blocks


QUOTED = re.compile(r"[\"\u201c]([^\"\u201c\u201d]+)[\"\u201d]")
NOT_FOR_READERS = {SourceKind.X_POST, SourceKind.INSTAGRAM, SourceKind.OWNER}


def for_readers(material: Material) -> Material:
    """Only published sources: what people said on X and Instagram is research for the owner."""
    sources = {n: s for n, s in material.sources.items() if s.kind not in NOT_FOR_READERS}
    claims = {n: c for n, c in material.claims.items() if c.source_id in sources}
    return Material(claims, sources)
