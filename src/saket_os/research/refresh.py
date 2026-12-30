"""Looks again at a part of a finished edition, and makes a new edition from the old one and that.

Nothing that was already paid for or written is asked for again. The old edition stays as it was,
with the owner's own edits, and the new one says what it took from it.
"""

import re
from collections.abc import Callable, Collection, Sequence
from dataclasses import dataclass

from saket_os.costs import cost_lines
from saket_os.decisions import accepted_decisions
from saket_os.errors import OwnerError
from saket_os.evidence import Source, SourceKind
from saket_os.preferences import preferences_text
from saket_os.research.answers import (
    CarouselIdeas,
    Ideas,
    Newsletter,
    Report,
    Section,
    Selection,
    Summary,
    Trends,
)
from saket_os.research.collect import Candidate, Gap
from saket_os.research.edition import Run, Spent, XFound, files_used
from saket_os.research.first_sources import FirstSources
from saket_os.research.ledger import (
    batch_material,
    ledger_lines,
    mixes_in_bookmarks,
    with_own_titles,
)
from saket_os.research.outside import INSTAGRAM, X
from saket_os.research.settings import ResearchSettings, SourceSettings, Use
from saket_os.research.steps import Claims, Read, extract_claims
from saket_os.research.versions import (
    FOLDER,
    Component,
    Manifest,
    Stage,
    came_from,
    edited_files,
    edition_names,
    finished,
    load_manifest,
    next_revision,
)
from saket_os.research.writing import (
    CAROUSEL_IDEAS,
    CAROUSEL_IDEAS_DATA,
    COST_HEADING,
    COVERED_HEADING,
    GAPS_HEADING,
    LIMITS_HEADING,
    Material,
    Writer,
    carousel_files,
    doubts_about,
    file_problems,
    gaps_part,
    ideas_file,
    ledger_file,
    newsletter_file,
    section_parts,
    summary_file,
    trends_file,
)
from saket_os.settings import Job
from saket_os.store import load
from saket_os.visuals.settings import looks_in_words
from saket_os.web import Link, PageError, links_in
from saket_os.workspace import Workspace

REST_ON_INSTAGRAM = (
    "ideas.json",
    CAROUSEL_IDEAS,
    CAROUSEL_IDEAS_DATA,
)  # it shows how to tell things, never what is true
REST_ON_NEWS = ("executive-summary.md", "trends.md", *REST_ON_INSTAGRAM, "newsletter.md")
OWN_FILES = {"manifest.json", "state"}
X_GAPS = {X.label, "X", "Discussions on X", "Posts about the events"}
WARNINGS = {
    Component.X: "A post is what somebody said, not proof. The numbers on it show attention.",
    Component.INSTAGRAM: "This is about presentation, not news. Another tool looked at the posts "
    "and nobody checked its numbers on Instagram. Use this for ideas, and make your own version.",
}
TITLES = {
    Component.NEWS: "news since then",
    Component.FIRST_SOURCES: "first sources that the news links to",
    Component.YOUTUBE: "more from YouTube",
    Component.X: "posts on X",
    Component.INSTAGRAM: "how creators present AI on Instagram",
}
PROMPTS = {Component.X: "x_posts", Component.INSTAGRAM: "creators"}


class NothingNewError(OwnerError):
    """Everything worked, and there was nothing to add."""


@dataclass(frozen=True)
class Added:
    component: Component
    material: Material
    note: str
    gaps: list[Gap]


@dataclass
class Refresh:
    run: Run
    base: Manifest
    known: Material  # what the old edition rests on

    @property
    def workspace(self) -> Workspace:
        return self.run.workspace

    def look(self, component: Component) -> Added | None:
        steps = self.run.manifest.steps
        self.run.prefix = component.value if steps == "main" else f"{steps}-{component.value}"
        looks: dict[Component, Callable[[], Added | None]] = {
            Component.NEWS: self._news,
            Component.FIRST_SOURCES: self._first_sources,
            Component.YOUTUBE: self._youtube,
            Component.X: self._x,
            Component.INSTAGRAM: self._instagram,
        }
        added = looks[component]()
        return added if added and added.material.claims else None

    def _new(self, item: Candidate) -> bool:
        return item.id not in self.known.sources

    def _gathered(
        self, component: Component, use: Use, feeds: Callable[[SourceKind], bool]
    ) -> Added:
        """The usual way from headlines to claims, over a part of the feeds."""
        run, everything, all_feeds = self.run, self.run.settings, self.run.sources
        now, base = self.workspace.now(), self.base
        since = base.covered_until if component is Component.NEWS else base.since
        run.settings = everything.model_copy(update={"use": use})
        chosen = tuple(feed for feed in all_feeds.feeds if feeds(feed.kind))
        run.sources = all_feeds.model_copy(update={"feeds": chosen})
        try:
            material, gaps, dropped = run.gather(
                since, now, useful=lambda item: self._new(item) and feeds(item.kind)
            )
        finally:
            run.settings, run.sources = everything, all_feeds
        run.manifest.claims_dropped += dropped
        note = f"{len(material.used)} sources from {since:%Y-%m-%d} to {now:%Y-%m-%d} gave claims"
        return Added(component, material, note, gaps)

    def _news(self) -> Added:
        use = Use(web_search=True, videos=False, paid_x_api=False, paid_x_search=False)
        added = self._gathered(Component.NEWS, use, lambda kind: kind is not SourceKind.VIDEO)
        self.run.manifest.until = self.workspace.now()
        return added

    def _youtube(self) -> Added:
        use = Use(web_search=False, videos=True, paid_x_api=False, paid_x_search=False)
        return self._gathered(Component.YOUTUBE, use, lambda kind: kind is SourceKind.VIDEO)

    def _first_sources(self) -> Added:
        """For the stories that the edition already has. Their pages are opened again for links."""
        run, whole = self.run, came_from(self.workspace, self.base)[-1]
        steps = f"{FOLDER}/{whole.edition}/state/{whole.steps}"
        chosen = load(self.workspace.store, f"{steps}-events.json", Selection)
        read = load(self.workspace.store, f"{steps}-sources.json", Read)
        if chosen is None or read is None:
            raise OwnerError("The edition's saved steps are gone, so its stories can't be followed")
        read.links = {
            source.id: links
            for source in read.sources
            if source.kind not in (SourceKind.VIDEO, SourceKind.X_POST)
            and (links := read.links.get(source.id) or self._links(source))
        }
        have = {source.id for source in read.sources}
        read.sources += [s for name, s in self.known.sources.items() if name not in have]
        first = run.step("first-sources", FirstSources, lambda: run.first(chosen, read))
        writer = self.workspace.provider(Job.WRITE)
        claims, sources = {}, {}
        mixed = mixes_in_bookmarks(self.workspace.store, whole.edition)  # it named the stories
        for number, pages in first.pages.items():
            title = pages[0].title if mixed else chosen.events[number].title
            some = run.step(
                f"claims-{number + 1}",
                Claims,
                lambda t=title, p=pages: extract_claims(writer, t, p),
            )
            claims |= {claim.id: claim for claim in some.claims}
            sources |= {page.id: page for page in pages}
        note = f"{len(sources)} pages were opened for {len(first.pages)} of the edition's stories"
        return Added(Component.FIRST_SOURCES, Material(claims, sources), note, [])

    def _links(self, source: Source) -> list[Link]:
        try:
            return links_in(self.workspace.web.get(source.url))
        except PageError:
            return []

    def _x(self) -> Added | None:
        """The report first. X itself only if the paid searches are switched on."""
        run, base = self.run, self.base
        reported = run.reports(X)
        found = run.step("x", XFound, lambda: self._posts(reported.sources))
        posts = [source for source in found.sources if source.id not in self.known.sources]
        run.manifest.x_files = [*base.x_files, *reported.files]
        material = run.claims_of_posts("x-claims", "Posts on X", posts)
        note = f"{len(posts)} posts were read and {len(material.used)} gave claims"
        return Added(Component.X, material, note, [*reported.gaps, *found.gaps])

    def _posts(self, reported: list[Source]) -> XFound:
        # The end of the period is now: a paid search can only find what it can still see.
        found = self.run.on_x(self.base.since, self.workspace.now(), reported)
        if not found.sources:  # not saved, so it can be tried again
            raise NothingNewError(
                "There is nothing new from X. No new report came, and the paid searches "
                + ("found nothing" if self.run.settings.use.paid_x_api else "are switched off")
            )
        return found

    def _instagram(self) -> Added | None:
        run = self.run
        reported = run.reports(INSTAGRAM)
        if not reported.files:
            return None
        run.manifest.instagram_files = [*self.base.instagram_files, *reported.files]
        material = run.instagram(reported)
        note = f"{len(reported.sources)} posts and notes were read"
        return Added(Component.INSTAGRAM, material, note, reported.gaps)

    # Writing

    def write(self, parts: Sequence[Added]) -> None:
        run, store, base = self.run, self.workspace.store, self.base
        manifest, day = run.manifest, f"{self.workspace.now():%Y-%m-%d}"
        old = f"{FOLDER}/{base.edition}"
        # Not only text: the owner may have put a picture there. The edition's PDF is made again.
        names = [n for n in store.names(old) if n not in OWN_FILES and n != base.pdf]
        files = {name: store.read(f"{old}/{name}") or b"" for name in names}
        report = files["research.md"].decode()
        known = {line.id for line in ledger_lines(files["sources.jsonl"].decode())}
        ledger = files["sources.jsonl"].decode()
        if mixes_in_bookmarks(store, base.edition):  # the new edition says that it keeps them apart
            lines = with_own_titles(ledger_lines(ledger))
            ledger = "".join(f"{line.model_dump_json()}\n" for line in lines)
        gaps = [gap for gap in base.gaps if not _settled(gap, parts)]
        news, provider = self.known, self.workspace.provider(Job.WRITE)
        checked: dict[str, str] = {}
        for part in parts:
            run.prefix = part.component.value
            writer = Writer(provider, part.material, run.settings.writing)
            prompt = PROMPTS.get(part.component, "added")
            section = run.step("section", Report, lambda w=writer, p=prompt: w.part(p))
            text = _section(day, part, section.sections)
            checked[f"{part.component.value}.md"] = text
            report = _insert(report, text, (LIMITS_HEADING, COVERED_HEADING))
            if doubts := doubts_about(part.material):
                report = _insert(report, doubts, (COVERED_HEADING,))
            said = f"- Added on {day}, {TITLES[part.component]}: {part.note}."
            report = _insert(report, said, (GAPS_HEADING,))
            new = [li for li in ledger_lines(ledger_file(part.material)) if li.id not in known]
            known |= {line.id for line in new}
            ledger += "".join(f"{line.model_dump_json()}\n" for line in new)
            gaps += [gap for gap in part.gaps if gap not in gaps]
            manifest.claims += len(part.material.claims)
            manifest.sources_read += len(part.material.used)
            if part.component is not Component.INSTAGRAM:
                news = Material(
                    {**news.claims, **part.material.claims},
                    {**news.sources, **part.material.sources},
                )
        run.prefix = manifest.steps
        manifest.gaps = gaps
        only_instagram = all(part.component is Component.INSTAGRAM for part in parts)
        rewritten = REST_ON_INSTAGRAM if only_instagram else REST_ON_NEWS
        checked |= self._derived(news, ledger, rewritten)
        spent = run.step("spent", Spent, lambda: Spent(lines=cost_lines(manifest.services)))
        report = report.replace(gaps_part(base.gaps), gaps_part(gaps))
        if spent.lines:
            used = "\n".join(f"- {line}" for line in spent.lines)
            heading = "" if COST_HEADING in report else f"{COST_HEADING}\n\n"
            report = f"{report.rstrip()}\n\n{heading}For what was added on {day}:\n\n{used}\n"
        # Only what is new is checked. The old report can hold links and words of the owner's.
        if problems := file_problems({"sources.jsonl": ledger, **checked}, tuple(checked)):
            raise OwnerError(f"The new edition failed its last check: {'; '.join(problems)}")
        derived = {name: checked[name].encode() for name in rewritten}
        files |= {"research.md": report.encode(), "sources.jsonl": ledger.encode(), **derived}
        manifest.rewritten = ["research.md", "sources.jsonl", *rewritten]
        manifest.edits_left_behind = edited_files(self.workspace, base, rewritten)
        for name, content in files.items():
            run.put(name, content)

    def _derived(self, news: Material, ledger: str, wanted: Collection[str]) -> dict[str, str]:
        """What rests on the research, written again from all of it."""
        run, workspace = self.run, self.workspace
        store = workspace.store
        material = Material(
            news.claims,
            news.sources,
            run.earlier_themes(),
            [decision.text for decision in accepted_decisions(store)],
            preferences_text(store),
        )
        provider = workspace.provider(Job.WRITE)
        writer = Writer(provider, material, run.settings.writing)
        public = Writer(provider, material.public, run.settings.writing)
        learned = [
            f"{line.title}: {claim.text}"  # the title says if it was a Reel or a carousel
            for line in ledger_lines(ledger)
            if line.kind == SourceKind.INSTAGRAM
            for claim in line.claims
        ]
        ideas = run.step("ideas", Ideas, lambda: public.ideas(learned))
        carousels = run.step(
            "carousels", CarouselIdeas, lambda: public.carousels(looks_in_words(), learned)
        )
        files = {"ideas.json": ideas_file(ideas), **carousel_files(carousels, material.public)}
        if "newsletter.md" in wanted:
            summary = run.step("summary", Summary, writer.summary)
            trends = run.step("trends", Trends, writer.trends)
            letter = run.step("newsletter", Newsletter, public.newsletter)
            gaps = run.manifest.gaps
            files |= {
                "executive-summary.md": summary_file(summary, material, gaps),
                "trends.md": trends_file(trends, material, gaps),
                "newsletter.md": newsletter_file(letter, material),
            }
        return files


def refresh(
    workspace: Workspace,
    settings: ResearchSettings,
    sources: SourceSettings,
    components: Sequence[Component],
    name: str | None = None,
) -> Manifest:
    """A new edition from a finished one and a new look at some of its parts."""
    base = finished(workspace, name)
    Run(workspace, settings, sources, base, began=workspace.now()).forget_posts()
    wanted = [component for component in Component if component in components]
    manifest = _started(workspace, base, wanted)
    manifest.runs += 1
    if manifest.stage is Stage.NO_EVIDENCE:
        manifest.stage, manifest.steps = Stage.STARTED, f"try{manifest.runs}"
    run = Run(workspace, settings, sources, manifest, began=workspace.now())
    known = batch_material(workspace.store, base.edition, private=True)
    work = Refresh(run, base, known)
    parts, refused = [], []
    for component in wanted:
        try:
            if part := work.look(component):
                parts.append(part)
        except OwnerError as error:
            if len(wanted) == 1:
                _nothing(run)
                raise
            refused.append(error)
    if not parts:
        _nothing(run)
        # A real failure is told before "nothing new", which a scheduled run takes for a success.
        failed = [error for error in refused if not isinstance(error, NothingNewError)]
        nothing = NothingNewError(
            f"Nothing new was found, so {base.edition} stays the one that counts"
        )
        raise [*failed, *refused, nothing][0]
    work.write(parts)
    manifest.refreshed = [part.component for part in parts]
    run.make_pdf()
    run.delivered()
    return manifest


def late_reports(workspace: Workspace, settings: ResearchSettings, week: str) -> list[Component]:
    """The tools whose report came after the week's edition was finished."""
    base = finished(workspace, None)
    if base.week != week:
        return []
    probe = base.model_copy(update={"edition": f"{week}-r0", "based_on": base.edition})
    run = Run(workspace, settings, SourceSettings.model_construct(), probe, began=workspace.now())
    found = {Component.X: X, Component.INSTAGRAM: INSTAGRAM}
    return [
        component
        for component, about in found.items()
        if not files_used(base, about) and run.new_reports(about)
    ]


def _started(workspace: Workspace, base: Manifest, wanted: list[Component]) -> Manifest:
    """The same refresh, if an earlier run of it was interrupted. Otherwise a new one."""
    names = [name for name in edition_names(workspace) if name[:10] == base.week]
    newest = load_manifest(workspace, names[-1])
    if (
        newest
        and newest.stage is not Stage.DELIVERED
        and (newest.based_on, newest.refreshed) == (base.edition, wanted)
    ):
        return newest
    kept = {"since", "until", "headlines", "events", "sources_read", "claims", "coverage"}
    return Manifest(
        edition=next_revision(workspace, base.week),
        mode=workspace.mode,
        started=workspace.now(),
        based_on=base.edition,
        refreshed=wanted,
        kept_apart=True,
        x_files=list(base.x_files),
        instagram_files=list(base.instagram_files),
        gaps=list(base.gaps),
        **{name: getattr(base, name) for name in kept},
    )


def _nothing(run: Run) -> None:
    run.manifest.stage = Stage.NO_EVIDENCE
    run.remember()
    run.forget_posts()


def _settled(gap: Gap, parts: Sequence[Added]) -> bool:
    """A gap that the new look closed. What is still missing comes back with the new gaps."""
    looked = {part.component for part in parts}
    if gap.source in X_GAPS or gap.source.startswith("X: "):
        return Component.X in looked
    if gap.source == INSTAGRAM.label:
        return Component.INSTAGRAM in looked
    watched = {
        source.publisher
        for part in parts
        if part.component is Component.YOUTUBE
        for source in part.material.used
    }
    return gap.source in watched


def _section(day: str, part: Added, sections: Sequence[Section]) -> str:
    title = f"## Added on {day}: {TITLES[part.component]}"
    warning = [WARNINGS[part.component]] if part.component in WARNINGS else []
    return "\n\n".join([title, *warning, *section_parts(sections, part.material, "###")])


def _insert(text: str, part: str, before: Sequence[str]) -> str:
    """In front of the first of these headings. At the end if the owner took them all out."""
    for heading in before:
        if place := re.search(rf"^{re.escape(heading)}$", text, re.MULTILINE):
            return f"{text[: place.start()]}{part}\n\n{text[place.start() :]}"
    return f"{text.rstrip()}\n\n{part}\n"
