"""Turns checked claims into the edition's files."""

import re
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Any

from pydantic import BaseModel, Field

from saket_os.asking import ask, instructions, voice
from saket_os.evidence import (
    Access,
    Claim,
    Nature,
    Passage,
    Record,
    Source,
    SourceKind,
    as_material,
    loose_figures,
    passage_problems,
    supported,
    without_links,
    without_loose_figures,
)
from saket_os.providers import Provider, Request
from saket_os.research.answers import (
    CarouselIdea,
    CarouselIdeas,
    Experiments,
    Ideas,
    Learning,
    Newsletter,
    Report,
    Section,
    Summary,
    Trends,
)
from saket_os.research.collect import Gap
from saket_os.research.settings import Writing
from saket_os.visuals.plan import Arc

CAROUSEL_IDEAS, CAROUSEL_IDEAS_DATA = "carousel-ideas.md", "carousel-ideas.json"
FILES = (
    "research.md",
    "executive-summary.md",
    "sources.jsonl",
    "ideas.json",
    CAROUSEL_IDEAS,
    CAROUSEL_IDEAS_DATA,
    "learning.md",
    "experiments.md",
    "trends.md",
    "newsletter.md",
)


MOST_HOOK = 14  # words. The prompt asks for less
CREATORS_HEADING = "## How creators present AI on Instagram"
LIMITS_HEADING = "## Limits and doubts about these claims"
COVERED_HEADING = "## What this week's research covered"
GAPS_HEADING = "## Coverage gaps"
COST_HEADING = "## What this edition used"
OWN_LABEL = re.compile(r"^[*_]*interpretation[*_]*:[*_]*\s*", re.IGNORECASE)


@dataclass(frozen=True)
class Material:
    claims: Mapping[str, Claim]
    sources: Mapping[str, Source]
    earlier_themes: Sequence[str] = ()
    accepted: Sequence[str] = ()
    preferences: str = ""  # what the owner asked us to remember

    @property
    def public(self) -> "Material":
        """Without what the owner saved for themselves, for anything that strangers may read.

        The names of earlier themes go too: those came from private material as well.
        """
        private = {s.id for s in self.sources.values() if s.access is Access.PRIVATE_EXPORT}
        claims = {n: claim for n, claim in self.claims.items() if claim.source_id not in private}
        sources = {name: source for name, source in self.sources.items() if name not in private}
        return replace(self, claims=claims, sources=sources, earlier_themes=())

    @property
    def used(self) -> list[Source]:
        cited = {claim.source_id for claim in self.claims.values()}
        return [source for name, source in self.sources.items() if name in cited]

    def shown(self, **more: object) -> str:
        return as_material(
            claims=list(self.claims.values()),
            sources=[
                {"id": s.id, "title": s.title, "publisher": s.publisher, "kind": s.kind.value}
                for s in self.used
            ],
            earlier_themes=list(self.earlier_themes),
            **more,
        )


class Drafted(Record):
    """Everything the models wrote, before it becomes files."""

    report: Report
    summary: Summary
    trends: Trends
    learning: Learning
    experiments: Experiments
    ideas: Ideas
    carousels: CarouselIdeas
    newsletter: Newsletter
    creators: Report | None = None  # how things are presented on Instagram. Not news


class Looked(Record):
    """One line of the coverage table."""

    where: str
    found: int
    shown: int  # to the model that picks the week's stories
    read: int
    cited: int


class Coverage(Record):
    looked: list[Looked] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)
    cost: list[str] = Field(default_factory=list)


def presentation(instagram: Material) -> list[str]:
    """What posts on Instagram did, with whether it was a Reel or a carousel."""
    return [
        f"{instagram.sources[claim.source_id].title}: {claim.text}"
        for claim in instagram.claims.values()
    ]


def citations(drafted: Drafted, claims: Mapping[str, Claim]) -> set[str]:
    """The sources that the finished files really cite. Instagram has its own part, so not here."""
    everything = drafted.model_dump(exclude={"creators"})
    cited = {claims[name].source_id for names in _all(everything, "claim_ids") for name in names}
    return cited | set(_all(everything, "read_next_source_id"))


def _all(value: Any, key: str) -> Iterator[Any]:
    """Whatever stands under this key, at any depth."""
    if isinstance(value, dict):
        for name, item in value.items():
            if name == key:
                yield item
            else:
                yield from _all(item, key)
    elif isinstance(value, list):
        for item in value:
            yield from _all(item, key)


def words(text: str) -> int:
    return len(re.findall(r"\S+", text))


def address(url: str) -> str:
    """A link target that can't end the Markdown link early."""
    return url.replace("(", "%28").replace(")", "%29")


@dataclass
class Writer:
    provider: Provider
    material: Material
    limits: Writing

    def _ask[Output: BaseModel](
        self,
        name: str,
        output: type[Output],
        problems: Callable[[Output], list[str]],
        news: bool = True,
        more: Mapping[str, object] | None = None,
        **values: object,
    ) -> Output:
        """`news=False` is for general knowledge and proposals, whose figures aren't reports.

        `more` is extra material that no claim may rest on.
        """
        claims = self.material.claims

        def all_problems(answer: Output) -> list[str]:
            loose = sorted(loose_figures(answer, claims)) if news else []
            return problems(answer) + (
                [f"No claim has these figures: {loose}. Remove them everywhere"] if loose else []
            )

        orders = instructions(name, **values)
        if self.material.preferences:
            orders += f"\n\n{self.material.preferences}"
        request = Request(orders, output, self.material.shown(**(more or {})))
        answer = without_links(ask(self.provider, request, all_problems).data)
        return without_loose_figures(answer, claims) if news else answer

    def _wrong(self, passages: Sequence[Passage]) -> list[str]:
        return passage_problems(passages, self.material.claims)

    def _unknown(self, claim_ids: Sequence[str]) -> list[str]:
        unknown = sorted(set(claim_ids) - set(self.material.claims))
        return [f"These claim IDs don't exist: {unknown}"] if unknown else []

    def _sections(self, sections: Sequence[Section]) -> list[Section]:
        kept = [
            Section(heading=s.heading, passages=supported(s.passages, self.material.claims))
            for s in sections
        ]
        return [section for section in kept if section.passages]

    def report(self) -> Report:
        least, most = self.limits.report_words
        answer = self._ask(
            "report",
            Report,
            lambda report: self._wrong([p for s in report.sections for p in s.passages]),
            least=min(least, 120 * len(self.material.claims)),
            most=most,
        )
        return Report(title=answer.title, sections=self._sections(answer.sections))

    def creators(self) -> Report:
        """Its own material: claims about posts on Instagram, and nothing else."""
        return self.part("creators")

    def part(self, prompt: str) -> Report:
        """One part of a report, about this writer's own material only."""
        answer = self._ask(
            prompt,
            Report,
            lambda report: self._wrong([p for s in report.sections for p in s.passages]),
        )
        return Report(title=answer.title, sections=self._sections(answer.sections))

    def summary(self) -> Summary:
        most, limit = self.limits.developments_max, self.limits.summary_words_max

        def problems(summary: Summary) -> list[str]:
            passages = [p for d in summary.developments for p in (d.what_changed, d.who_benefits)]
            found = self._wrong(passages)
            if any(not d.what_changed.claim_ids for d in summary.developments):
                found.append("Every development needs claim IDs for what changed")
            if (length := words(summary_file(summary, self.material, []))) > limit:
                found.append(f"It has {length} words. The limit is {limit}")
            return found

        answer = self._ask("summary", Summary, problems, most=most, words=limit)
        kept = [
            development
            for development in answer.developments
            if development.what_changed.claim_ids
            and not self._wrong([development.what_changed, development.who_benefits])
        ][:most]
        while (
            kept
            and words(
                summary_file(answer.model_copy(update={"developments": kept}), self.material, [])
            )
            > limit
        ):
            kept.pop()  # the least important comes last
        return answer.model_copy(update={"developments": kept})

    def trends(self) -> Trends:
        answer = self._ask(
            "trends",
            Trends,
            lambda trends: self._wrong(
                [p for theme in trends.themes for p in (theme.evidence, theme.counterexample)]
            ),
        )
        return Trends(
            themes=[
                theme
                for theme in answer.themes
                if theme.evidence.claim_ids
                and not self._wrong([theme.evidence, theme.counterexample])
            ]
        )

    def learning(self) -> Learning:
        known = {source.id for source in self.material.used}

        def problems(learning: Learning) -> list[str]:
            wrong = sorted({c.read_next_source_id for c in learning.concepts} - known)
            return [f"These source IDs don't exist: {wrong}"] if wrong else []

        answer = self._ask("learning", Learning, problems, news=False)
        return Learning(concepts=[c for c in answer.concepts if c.read_next_source_id in known])

    def experiments(self) -> Experiments:
        answer = self._ask(
            "experiments",
            Experiments,
            lambda e: self._unknown([name for x in e.experiments for name in x.claim_ids]),
            news=False,
        )
        return Experiments(
            experiments=[x for x in answer.experiments if not self._unknown(x.claim_ids)]
        )

    def ideas(self, presentation: Sequence[str] = ()) -> Ideas:
        """`presentation` is what was learned from Instagram: how to tell it, not what is true."""
        (least, most), shortlist = self.limits.ideas, self.limits.idea_shortlist

        def problems(ideas: Ideas) -> list[str]:
            found = self._unknown([name for idea in ideas.ideas for name in idea.claim_ids])
            if len(ideas.ideas) < least and not ideas.reason_for_shortfall.strip():
                found.append(f"There are fewer than {least} ideas and no reason is given")
            if {pick.title for pick in ideas.shortlist} - {idea.title for idea in ideas.ideas}:
                found.append("The shortlist names an idea that isn't in the list")
            return found

        # Not in the material, which the model is told not to take orders from.
        decisions = "\n".join(f"  - {text}" for text in self.material.accepted) or "  - None now."
        answer = self._ask(
            "ideas",
            Ideas,
            problems,
            least=least,
            most=most,
            shortlist=shortlist,
            decisions=decisions,
            more={"presentation": list(presentation)},
        )
        kept = [i for i in answer.ideas if i.claim_ids and not self._unknown(i.claim_ids)][:most]
        titles = {idea.title for idea in kept}
        reason = answer.reason_for_shortfall.strip()
        if len(kept) < least and not reason:
            reason = "The evidence supported fewer ideas than usual."
        return Ideas(
            ideas=kept,
            shortlist=[pick for pick in answer.shortlist if pick.title in titles][:shortlist],
            reason_for_shortfall=reason,
        )

    def carousels(
        self, looks: Mapping[str, str], presentation: Sequence[str] = ()
    ) -> CarouselIdeas:
        """The best first. `presentation` is how others tell things, as for the other ideas."""
        least, most = self.limits.carousel_ideas

        def wrong(idea: CarouselIdea) -> list[str]:
            found = self._unknown(idea.claim_ids)
            if not idea.claim_ids:
                found.append("It rests on no claim")
            if len(idea.hooks) != 3 or any(not 2 <= words(h) <= MOST_HOOK for h in idea.hooks):
                found.append(f"It needs three openings of at most {MOST_HOOK} words")
            if not 4 <= idea.slides <= 12 or len(idea.beats) != idea.slides:
                found.append("It has 4 to 12 slides, with one beat for each")
            if idea.look not in looks:
                found.append(f"There is no look {idea.look!r}")
            return found

        def problems(answer: CarouselIdeas) -> list[str]:
            found = [f"{i.title!r}: {'. '.join(p)}" for i in answer.ideas if (p := wrong(i))]
            if len(answer.ideas) < least and not answer.reason_for_shortfall.strip():
                found.append(f"There are fewer than {least} ideas and no reason is given")
            return found

        decisions = "\n".join(f"  - {text}" for text in self.material.accepted) or "  - None now."
        answer = self._ask(
            "carousel_ideas",
            CarouselIdeas,
            problems,
            least=least,
            most=most,
            arcs=", ".join(Arc),
            looks="; ".join(f"`{name}` ({about})" for name, about in looks.items()),
            decisions=decisions,
            more={"presentation": list(presentation)},
        )
        kept = [idea for idea in answer.ideas if not wrong(idea)][:most]
        reason = answer.reason_for_shortfall.strip()
        if len(kept) < least and not reason:
            reason = "The evidence supported fewer ideas than usual."
        return CarouselIdeas(ideas=kept, reason_for_shortfall=reason)

    def newsletter(self) -> Newsletter:
        least, most = self.limits.newsletter_words

        def problems(newsletter: Newsletter) -> list[str]:
            found = self._wrong([p for s in newsletter.sections for p in s.passages])
            length = words(newsletter_file(newsletter, self.material))
            if length > most:
                found.append(f"It has {length} words. The limit is {most}")
            return found

        answer = self._ask(
            "newsletter", Newsletter, problems, least=least, most=most, voice=voice()
        )
        return answer.model_copy(update={"sections": self._sections(answer.sections)})


WITHOUT_LINK = "the tool's own notes"  # what Instagram's report says of itself


def _links(passage: Passage, material: Material, show_ids: bool) -> str:
    """Links chosen by code from the claims, never copied from a model's text."""
    natures: dict[str, set[Nature]] = {}
    for name in passage.claim_ids:
        claim = material.claims[name]
        natures.setdefault(claim.source_id, set()).add(claim.nature)
    links = []
    for name, kinds in natures.items():
        source = material.sources[name]
        if not source.url:
            if source.kind is SourceKind.INSTAGRAM:
                links.append(WITHOUT_LINK)
            continue  # the owner's own words need no link
        label = _label(source.publisher) + (f", {name}" if show_ids else "")
        if show_ids and kinds != {Nature.FACT}:
            label += f", {' and '.join(sorted(kinds))}"
        links.append(f"[{label}]({address(source.url)})")
    return f" ({'; '.join(links)})" if links else ""


def _label(text: str) -> str:
    return re.sub(r"[\[\]()\n]", " ", text).strip()


def cited(passage: Passage, material: Material, show_ids: bool = True) -> str:
    return passage.text.strip() + _links(passage, material, show_ids)


def section_parts(sections: Sequence[Section], material: Material, level: str) -> list[str]:
    parts = []
    for section in sections:
        parts.append(f"{level} {section.heading}")
        for passage in section.passages:
            text = cited(passage, material)
            if not passage.claim_ids:  # the model sometimes writes the label too
                text = f"*Interpretation:* {OWN_LABEL.sub('', text)}"
            parts.append(text)
    return parts


def report_file(
    report: Report,
    material: Material,
    gaps: Sequence[Gap],
    coverage: Coverage,
    creators: tuple[Report, Material] | None = None,
) -> str:
    parts = [f"# {report.title}", *section_parts(report.sections, material, "##")]
    if creators and creators[0].sections:
        parts += _creators_part(*creators)
    if doubts := doubts_about(material):
        parts += [LIMITS_HEADING, doubts]
    parts += [coverage_part(coverage), gaps_part(gaps), *cost_part(coverage)]
    return "\n\n".join(parts) + "\n"


def doubts_about(material: Material) -> str:
    return "\n".join(
        f"- {claim.text} **{claim.confidence.value}**: {claim.caveat}"
        for claim in material.claims.values()
        if claim.caveat
    )


def _creators_part(creators: Report, material: Material) -> list[str]:
    return [
        CREATORS_HEADING,
        "This is about presentation, not news. Another tool looked at the posts. Its numbers are "
        "what it reported, and nobody checked them on Instagram. Use this for ideas, and make "
        "your own version.",
        *section_parts(creators.sections, material, "###"),
    ]


def cost_part(coverage: Coverage) -> list[str]:
    if not coverage.cost:
        return []
    return [COST_HEADING, "\n".join(f"- {line}" for line in coverage.cost)]


def coverage_part(coverage: Coverage) -> str:
    rows = [
        "| Where | Found | Shown to the model | Read in depth | Cited |",
        "|---|---|---|---|---|",
        *(f"| {r.where} | {r.found} | {r.shown} | {r.read} | {r.cited} |" for r in coverage.looked),
    ]
    notes = "\n".join(f"- {note}" for note in coverage.notes)
    return "\n\n".join([COVERED_HEADING, "\n".join(rows), notes]).strip()


def summary_file(summary: Summary, material: Material, gaps: Sequence[Gap]) -> str:
    parts = ["# This week in five minutes"]
    if not summary.developments:
        parts.append("The evidence was too thin for a headline this week. See the coverage below.")
    for number, development in enumerate(summary.developments, start=1):
        parts += [
            f"## {number}. {development.headline}",
            f"**What changed:** {cited(development.what_changed, material)}",
            f"**Who benefits:** {cited(development.who_benefits, material)}",
            f"**Try this:** {development.try_this}",
        ]
    if summary.decisions_needed:
        parts += ["## Decisions for you", "\n".join(f"- {d}" for d in summary.decisions_needed)]
    return "\n\n".join([*parts, gaps_part(gaps)]) + "\n"


def gaps_part(gaps: Sequence[Gap]) -> str:
    lines = [f"- {gap.source} {gap.reason.value}." for gap in gaps]
    return f"{GAPS_HEADING}\n\n" + ("\n".join(lines) if lines else "None that we know of.")


def trends_file(trends: Trends, material: Material, gaps: Sequence[Gap]) -> str:
    publishers = {source.publisher for source in material.used}
    parts = [
        "# Trends",
        f"Based on {len(material.claims)} claims from {len(material.used)} sources and "
        f"{len(publishers)} publishers in one week. That is a small sample, so read these as "
        "leads, not measurements.",
    ]
    if not trends.themes:
        parts.append("Nothing connected two or more events this week.")
    for theme in trends.themes:
        parts += [
            f"## {theme.name} ({theme.signal.value})",
            cited(theme.evidence, material),
            f"**Reason to doubt it:** {cited(theme.counterexample, material)}",
        ]
    return "\n\n".join([*parts, gaps_part(gaps)]) + "\n"


def learning_file(learning: Learning, material: Material) -> str:
    parts = ["# Worth understanding this week"]
    for concept in learning.concepts:
        source = material.sources[concept.read_next_source_id]
        parts += [
            f"## {concept.name}",
            concept.plain,
            f"**For an engineer:** {concept.deeper}",
            f"**Read next:** [{_label(source.title)}]({address(source.url)})",
            f"**Answer from memory next week:** {concept.question}",
        ]
    return "\n\n".join(parts) + "\n"


def experiments_file(experiments: Experiments, material: Material) -> str:
    parts = ["# Experiments to try", "These are proposals. Nobody has run them."]
    for item in experiments.experiments:
        tested = Passage(text="", claim_ids=item.claim_ids)
        steps = "\n".join(f"{number}. {step}" for number, step in enumerate(item.steps, start=1))
        parts += [
            f"## Proposal: {item.title}",
            f"**Question:** {item.question}{cited(tested, material)}",
            f"**You need:** {item.needed}",
            steps,
            f"**You might see:** {item.expect}",
            f"**Judge it by:** {item.judge}",
            f"**Time and cost:** about {item.minutes} minutes, {item.cost}",
        ]
    return "\n\n".join(parts) + "\n"


def carousel_files(carousels: CarouselIdeas, material: Material) -> dict[str, str]:
    return {
        CAROUSEL_IDEAS: carousels_file(carousels, material),
        CAROUSEL_IDEAS_DATA: carousels.model_dump_json(indent=2) + "\n",
    }


def ideas_file(ideas: Ideas) -> str:
    return ideas.model_dump_json(indent=2) + "\n"


def carousels_file(carousels: CarouselIdeas, material: Material) -> str:
    """To read. The program reads the same ideas from carousel-ideas.json."""
    parts = [
        "# Carousel ideas",
        "The strongest first. Choose one by its number. How well any of them will do is unknown.",
    ]
    if carousels.reason_for_shortfall:
        parts.append(carousels.reason_for_shortfall)
    for number, idea in enumerate(carousels.ideas, start=1):
        hooks = "\n".join(f"  {n}. {hook}" for n, hook in enumerate(idea.hooks, start=1))
        beats = "\n".join(f"{n}. {beat}" for n, beat in enumerate(idea.beats, start=1))
        rests = Passage(text="**Rests on:**", claim_ids=idea.claim_ids)
        parts += [
            f"## {number}. {idea.title}",
            f"- **Openings:**\n{hooks}\n"
            f"- **For:** {idea.audience.value}, in {idea.language.value}. {idea.tone}\n"
            f"- **Appeal:** {idea.appeal}\n"
            f"- **Why save, share or swipe:** {idea.why_share}\n"
            f"- **Story:** {idea.arc.value.replace('_', ' ')}, {idea.slides} slides, "
            f"look: {idea.look}",
            beats,
            cited(rests, material),
        ]
        if idea.ask_owner:
            parts.append(f"**You could add:** {idea.ask_owner}")
    return "\n\n".join(parts) + "\n"


def newsletter_file(newsletter: Newsletter, material: Material) -> str:
    parts = [f"# {newsletter.subject}", newsletter.opening]
    for section in newsletter.sections:
        parts.append(f"## {section.heading}")
        parts += [cited(passage, material, show_ids=False) for passage in section.passages]
    return "\n\n".join([*parts, newsletter.closing]) + "\n"


class LedgerClaim(Record):
    id: str
    text: str
    quote: str
    confidence: str
    caveat: str
    event: str
    nature: str = Nature.FACT.value


class LedgerLine(Record):
    """One line of sources.jsonl: a source and every claim that rests on it."""

    id: str
    url: str
    title: str
    publisher: str
    author: str
    published: str
    observed: str
    kind: str
    access: str
    claims: list[LedgerClaim]


def ledger_file(material: Material) -> str:
    lines = []
    for source in material.used:
        claims = [claim for claim in material.claims.values() if claim.source_id == source.id]
        line = LedgerLine(
            id=source.id,
            url=source.url,
            title=source.title,
            publisher=source.publisher,
            author=source.author,
            published=source.published.isoformat() if source.published else "",
            observed=source.observed.isoformat(),
            kind=source.kind,
            access=source.access,
            claims=[
                LedgerClaim(
                    id=claim.id,
                    text=claim.text,
                    quote=claim.quote,
                    confidence=claim.confidence,
                    caveat=claim.caveat,
                    event=claim.event,
                    nature=claim.nature,
                )
                for claim in claims
            ],
        )
        lines.append(line.model_dump_json())
    return "\n".join(lines) + "\n"


def edition_files(
    drafted: Drafted,
    material: Material,
    gaps: Sequence[Gap],
    coverage: Coverage,
    instagram: Material,
) -> dict[str, str]:
    creators = (drafted.creators, instagram) if drafted.creators else None
    ledger = ledger_file(material) + (ledger_file(instagram) if creators else "")
    return {
        "research.md": report_file(drafted.report, material, gaps, coverage, creators),
        "executive-summary.md": summary_file(drafted.summary, material, gaps),
        "sources.jsonl": ledger,
        "ideas.json": ideas_file(drafted.ideas),
        **carousel_files(drafted.carousels, material.public),
        "learning.md": learning_file(drafted.learning, material),
        "experiments.md": experiments_file(drafted.experiments, material),
        "trends.md": trends_file(drafted.trends, material, gaps),
        "newsletter.md": newsletter_file(drafted.newsletter, material),
    }


def file_problems(
    files: Mapping[str, str], wanted: Sequence[str] = FILES, sources_file: str = "sources.jsonl"
) -> list[str]:
    """The last check before delivery: every ID and link in the files is in the ledger."""
    ledger = [LedgerLine.model_validate_json(line) for line in files[sources_file].splitlines()]
    sources, addresses = {line.id for line in ledger}, {address(line.url) for line in ledger}
    claims = {claim.id for line in ledger for claim in line.claims}
    problems = [f"{name} is missing" for name in wanted if not files.get(name, "").strip()]
    for name, text in files.items():
        if name == sources_file:
            continue
        if set(re.findall(r"\bs-[0-9a-f]{10}\b", text)) - sources:
            problems.append(f"{name} cites a source that isn't in {sources_file}")
        if set(re.findall(r"\bc-[0-9a-f]{10}\b", text)) - claims:
            problems.append(f"{name} cites a claim that isn't in {sources_file}")
        if set(re.findall(r"\]\((https?://[^)\s]+)\)", text)) - addresses:
            problems.append(f"{name} has a link that isn't in {sources_file}")
    return problems
