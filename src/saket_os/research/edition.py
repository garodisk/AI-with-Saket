"""Runs one edition from start to finish, and picks up where an interrupted run stopped."""

from collections import Counter
from collections.abc import Callable, Collection, Mapping, Sequence
from contextlib import suppress
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from enum import StrEnum
from itertools import batched

from pydantic import BaseModel, Field

from saket_os.alerts import AlertRecord, Attachment, send_once
from saket_os.costs import NAMES, charged, collected_before, cost_lines, usd, warnings
from saket_os.decisions import accepted_decisions
from saket_os.editions import NEW_YORK, Edition, edition_for
from saket_os.errors import OwnerError
from saket_os.evidence import Access, Record, Source, SourceKind
from saket_os.inbox.settings import load_inbox_settings
from saket_os.preferences import preferences_text
from saket_os.providers import Provider, Usage
from saket_os.research.answers import (
    CarouselIdeas,
    Experiments,
    Ideas,
    Learning,
    Newsletter,
    Report,
    Selection,
    Summary,
    Trends,
)
from saket_os.research.collect import (
    Candidate,
    Collected,
    Gap,
    GapReason,
    collect,
    collected_between,
)
from saket_os.research.first_sources import FirstSources, find_first_sources
from saket_os.research.ledger import private_material
from saket_os.research.outside import (
    EVERY,
    INSTAGRAM,
    About,
    X,
    forget_old_reports,
    reports_up_to,
    sources_of,
)
from saket_os.research.reading import ReadingList, by_count, choose, readable
from saket_os.research.reports import Brought, bring_in
from saket_os.research.settings import ResearchSettings, SourceSettings
from saket_os.research.shortlist import about, shortlist
from saket_os.research.steps import (
    Claims,
    Posts,
    Read,
    Reader,
    extract_claims,
    find_discussions,
    search_web,
    search_x,
    select,
)
from saket_os.research.versions import (
    FOLDER,
    Late,
    Manifest,
    Stage,
    UsageLine,
    edition_names,
    latest_delivered,
    load_manifest,
    manifest_path,
    next_revision,
    use,
    write_history,
)
from saket_os.research.weekly import TITLE, Weekly, highlights, in_words, pdf_name
from saket_os.research.writing import (
    FILES,
    Coverage,
    Drafted,
    Looked,
    Material,
    Writer,
    citations,
    edition_files,
    file_problems,
    ledger_file,
    presentation,
    summary_file,
)
from saket_os.research.x_discovery import (
    as_candidate,
    as_source,
    best_posts,
    checked,
    discover,
    forget_old,
    posts_between,
)
from saket_os.research.x_ranking import Ranked
from saket_os.research.youtube import ChosenVideos, choose_videos
from saket_os.safe_log import log_error
from saket_os.settings import Job
from saket_os.store import Delivered, checksum, deliver, load, save
from saket_os.usage import merged
from saket_os.visuals.settings import load_visual_settings, looks_in_words
from saket_os.workspace import Workspace

THEMES_FROM_EDITIONS = 4
LATE = "late"  # the steps of what is added on Monday evening to an early edition
LONGEST_TITLE = 120
LEAD_LENGTH = 600
MOST_ATTACHED = 17_000_000  # Gmail takes 25 MB, and an attachment grows by a third on the way


class Outcome(StrEnum):
    DELIVERED = "delivered"
    ALREADY_DELIVERED = "already_delivered"
    LATE_ADDITIONS = "late_additions"
    REFRESHED = "refreshed"
    NO_EVIDENCE = "no_evidence"


AT_ONCE = 8  # posts from another tool's report in one request

# The coverage table, in this order.
PLACES = {
    SourceKind.OFFICIAL: "Companies and projects",
    SourceKind.REPOSITORY: "Releases on GitHub",
    SourceKind.RESEARCH: "Research",
    SourceKind.NEWS: "News",
    SourceKind.COMMUNITY: "Writers and communities",
    SourceKind.VIDEO: "YouTube",
    SourceKind.WEB: "Web search",
    SourceKind.X_POST: "X",
    SourceKind.ORIGIN: "First sources that the news links to",
}


class Spent(Record):
    lines: list[str]


class Exported(Record):
    """What another tool reported about Instagram or X."""

    files: list[str]
    sources: list[Source]
    notes: list[str] = Field(default_factory=list)  # what the tool said around the posts
    found: int = 0  # posts and notes in the files, before the limit
    gaps: list[Gap] = Field(default_factory=list)


class XFound(Record):
    """The best posts of the period, from every way we have, before any story is chosen."""

    reported: list[Source] = Field(default_factory=list)  # by another tool, for nothing extra
    ranked: list[Ranked]
    discussions: list[Source]
    collected: int  # posts of the period, from every search so far
    gaps: list[Gap]

    @property
    def sources(self) -> list[Source]:
        """Each post once. What X itself said about it wins."""
        found = [*self.reported, *self.discussions, *(as_source(item.post) for item in self.ranked)]
        return list({source.id: source for source in found}.values())


@dataclass
class Run:
    workspace: Workspace
    settings: ResearchSettings
    sources: SourceSettings
    manifest: Manifest
    began: datetime
    prefix: str = ""

    def __post_init__(self) -> None:
        self.prefix = self.prefix or self.manifest.steps
        self._brought: Brought | None = None
        self._usage_before = dict(self.manifest.usage)
        self._minutes_before = self.manifest.minutes
        self._services_before = list(self.manifest.services)

    @property
    def folder(self) -> str:
        return f"{FOLDER}/{self.manifest.edition}"

    def remember(self) -> None:
        """Saves the manifest, with what every run of this edition has used so far."""
        for job, used in self.workspace.usage().items():
            before = self._usage_before.get(job)
            total = used + (Usage(**before.model_dump()) if before else Usage())
            self.manifest.usage[job.value] = UsageLine(
                calls=total.calls,
                input_tokens=total.input_tokens,
                output_tokens=total.output_tokens,
                cost_usd=total.cost_usd,
            )
        self.manifest.services = merged([*self._services_before, *self.workspace.meter.lines])
        spent = (self.workspace.now() - self.began).total_seconds() / 60
        self.manifest.minutes = round(self._minutes_before + spent, 1)
        save(self.workspace.store, manifest_path(self.manifest.edition), self.manifest)

    def step[Output: BaseModel](
        self, name: str, shape: type[Output], work: Callable[[], Output]
    ) -> Output:
        """Does a step once. A later run reads the saved result instead of paying again."""
        path = f"{self.folder}/state/{self.prefix}-{name}.json"
        done = load(self.workspace.store, path, shape)
        if done is not None:
            return done
        try:
            result = work()
        except Exception:
            # What it used is written down, so that a later run of this edition counts it too.
            with suppress(OwnerError):
                self.remember()
            raise
        save(self.workspace.store, path, result)
        self.remember()
        return result

    def optional_provider(
        self, job: Job, wanted: bool, label: str
    ) -> tuple[Provider | None, list[Gap]]:
        if not wanted:
            return None, [Gap(source=label, reason=GapReason.SWITCHED_OFF)]
        try:
            return self.workspace.provider(job), []
        except OwnerError:
            return None, [Gap(source=label, reason=GapReason.NO_CREDENTIAL)]

    # The steps, in order

    def headlines(self, since: datetime, until: datetime, leads: Sequence[str] = ()) -> Collected:
        now = self.workspace.now()
        store = self.workspace.store
        fresh = collect(self.workspace.web, store, self.sources.feeds, since, now)
        items = collected_between(store, since, until, now)
        provider, gaps = self.optional_provider(
            Job.SEARCH_WEB, self.settings.use.web_search, "Web search"
        )
        if provider:
            try:
                found = search_web(provider, items, since, until, limit=25, leads=leads)
                items = [*found, *items]
                gaps = [] if found else [Gap(source="Web search", reason=GapReason.NOTHING_FOUND)]
            except OwnerError:
                gaps = [Gap(source="Web search", reason=GapReason.PROVIDER_FAILED)]
        return Collected(items=items, gaps=[*fresh.gaps, *gaps], feeds_read=fresh.feeds_read)

    def on_x(self, since: datetime, until: datetime, reported: Sequence[Source] = ()) -> XFound:
        """Another tool's report first. Paid searches only if they are switched on."""
        workspace, settings = self.workspace, self.settings
        now, store = workspace.now(), workspace.store
        found = XFound(reported=list(reported), ranked=[], discussions=[], collected=0, gaps=[])
        if settings.use.paid_x_api:
            run = discover(workspace.x, store, self.sources.x, now, counted_at=until)
            found.ranked = best_posts(store, self.sources.x, settings.x, since, until)
            found.collected = len(posts_between(store, since, until))
            found.gaps += run.gaps
        else:
            forget_old(store, now)
        # A second paid look at the same week isn't worth it.
        if not settings.use.paid_x_search or self.prefix == LATE:
            return found
        grok, gaps = self.optional_provider(Job.SEARCH_X, True, "Discussions on X")
        if grok:
            limit = settings.limits.discussions
            try:
                posts = find_discussions(grok, found.sources, limit, since, until)
                said = self.said_by_x(posts)
                found.discussions = [real for p in posts if (real := said.get(p.id, p))]
            except OwnerError:
                gaps = [Gap(source="Discussions on X", reason=GapReason.PROVIDER_FAILED)]
        found.gaps += gaps
        return found

    def videos(self, items: list[Candidate]) -> ChosenVideos:
        if not self.settings.use.videos:
            return ChosenVideos(ids=[i.id for i in items if i.kind is SourceKind.VIDEO])
        return choose_videos(
            self.workspace.youtube, items, self.settings.videos, self.workspace.now()
        )

    def said_by_x(self, posts: list[Source]) -> dict[str, Source | None]:
        workspace = self.workspace
        if not self.settings.use.paid_x_api:
            return {}
        return checked(workspace.x, workspace.store, posts, self.settings.x.confirm)

    def read(
        self,
        chosen: Selection,
        items: list[Candidate],
        ready: list[Source],
        lengths: ChosenVideos,
    ) -> Read:
        video, video_gaps = self.optional_provider(
            Job.WATCH_VIDEO, self.settings.use.videos, "YouTube videos"
        )
        now = self.workspace.now()
        posts = {source.id: source for source in ready}
        reader = Reader(self.workspace.web, self.settings, video, now, posts, lengths.minutes)
        by_id = {item.id: item for item in items}
        events = [[reader.read(by_id[name]) for name in e.headline_ids] for e in chosen.events]
        sources = {source.id: source for event in events for source in event}
        return Read(
            sources=list(sources.values()),
            events=[[source.id for source in event] for event in events],
            gaps=[*reader.gaps, *video_gaps],
            links=reader.links,
        )

    def first(self, chosen: Selection, read: Read) -> FirstSources:
        workspace, limits = self.workspace, self.settings.limits
        writer = workspace.provider(Job.WRITE)
        most, characters = limits.first_sources_per_event, limits.characters_per_source
        return find_first_sources(
            writer, workspace.web, chosen, read, most, characters, workspace.now()
        )

    def posts(
        self, chosen: Selection, private: Collection[str], since: datetime, until: datetime
    ) -> Posts:
        """A step of its own, so that an interrupted run doesn't pay for the search again."""
        if not self.settings.use.paid_x_search:
            return Posts(posts={}, gaps=[])
        x, gaps = self.optional_provider(Job.SEARCH_X, True, "Posts about the events")
        if x is None:
            return Posts(posts={}, gaps=gaps)
        # What rests only on the owner's bookmarks isn't looked for: a query leaves the house.
        events = [n for n, e in enumerate(chosen.events) if set(e.headline_ids) - set(private)]
        if not events:
            return Posts(posts={}, gaps=[])
        titles = [chosen.events[n].title for n in events]
        try:
            about = search_x(x, titles, self.settings, since, until)
            found = {events[place]: some for place, some in about.items()}
        except OwnerError:
            failed = Gap(source="Posts about the events", reason=GapReason.PROVIDER_FAILED)
            return Posts(posts={}, gaps=[failed])
        said = self.said_by_x([post for some in found.values() for post in some])
        found = {n: [r for p in some if (r := said.get(p.id, p))] for n, some in found.items()}
        nothing = Gap(source="Posts about the events", reason=GapReason.NOTHING_FOUND)
        return Posts(posts=found, gaps=[] if found else [nothing])

    def gather(
        self,
        since: datetime,
        until: datetime,
        leads: Sequence[str] = (),
        reported: Sequence[Source] = (),
        useful: Callable[[Candidate], bool] = lambda _item: True,
    ) -> tuple[Material, list[Gap], int]:
        """Everything up to checked claims."""
        headlines = self.step("headlines", Collected, lambda: self.headlines(since, until, leads))
        headlines.items = [item for item in headlines.items if useful(item)]
        self.manifest.headlines = max(self.manifest.headlines, len(headlines.items))
        x = self.step("x", XFound, lambda: self.on_x(since, until, reported))
        videos = self.step("videos", ChosenVideos, lambda: self.videos(headlines.items))
        posts_found = [as_candidate(source) for source in x.sources]
        feeds, room = self.sources.feeds, self.settings.limits.candidates - len(posts_found)
        items = [
            *posts_found,
            *shortlist(headlines.items, feeds, videos, self.settings, room),
        ]
        if not items:
            return Material({}, {}), [*headlines.gaps, *x.gaps, *videos.gaps], 0
        # The settings may have changed since the stories were chosen, and so may the short list.
        everything = [*posts_found, *headlines.items]
        writer = self.workspace.provider(Job.WRITE)
        known = about(items, feeds, videos)
        private = {source.id for source in x.sources if not source.is_open}
        headlines_by_id = {item.id: item for item in everything}

        def choose() -> Selection:
            """What is saved has open titles only, because a later refresh reads it again."""
            events = select(writer, items, known, self.settings)
            return with_open_titles(events, headlines_by_id, private)

        chosen = self.step("events", Selection, choose)
        read = self.step("sources", Read, lambda: self.read(chosen, everything, x.sources, videos))
        first = self.step("first-sources", FirstSources, lambda: self.first(chosen, read))
        posts = self.step("posts", Posts, lambda: self.posts(chosen, private, since, until))
        sources = {source.id: source for source in read.sources}
        sources |= {page.id: page for found in first.pages.values() for page in found}
        sources |= {post.id: post for found in posts.posts.values() for post in found}
        claims, dropped = {}, 0
        for number, (event, names) in enumerate(zip(chosen.events, read.events, strict=True)):
            title = event.title
            used = first.pages.get(number, []) + [sources[name] for name in names]
            used += posts.posts.get(number, [])
            found = self.step(
                f"claims-{number + 1}", Claims, lambda t=title, u=used: extract_claims(writer, t, u)
            )
            claims |= {claim.id: claim for claim in found.claims}
            dropped += found.dropped
        material = Material(
            claims,
            sources,
            self.earlier_themes(),
            [decision.text for decision in accepted_decisions(self.workspace.store)],
            preferences_text(self.workspace.store),
        )
        if self.prefix == self.manifest.steps:
            self.manifest.coverage = self.covered(headlines, x, videos, items, read, posts, first)
        return material, [*headlines.gaps, *x.gaps, *videos.gaps, *read.gaps, *posts.gaps], dropped

    def covered(
        self,
        headlines: Collected,
        x: XFound,
        videos: ChosenVideos,
        shown: list[Candidate],
        read: Read,
        posts: Posts,
        first: FirstSources,
    ) -> Coverage:
        """Counted by code from the saved steps, so that no model describes its own work."""
        about_events = [post for found in posts.posts.values() for post in found]
        found = Counter([i.kind for i in headlines.items] + [s.kind for s in x.sources])
        origins = [page for pages in first.pages.values() for page in pages]
        found.update(source.kind for source in [*about_events, *origins])
        offered = Counter(item.kind for item in shown)
        in_depth = Counter(s.kind for s in [*read.sources, *about_events, *origins])
        looked = [
            Looked(
                where=PLACES[kind],
                found=found[kind],
                shown=offered[kind],
                read=in_depth[kind],
                cited=0,  # known once the files are written
            )
            for kind in PLACES
        ]
        watched = [s.id for s in read.sources if s.access is Access.MODEL_NOTES]
        longest = self.settings.videos.minutes_each
        minutes = sum(min(videos.minutes.get(name, longest), longest) for name in watched)
        notes = [
            f"Feeds read: {headlines.feeds_read} of {len(self.sources.feeds)}.",
            *self.about_x(x, len(about_events)),
            f"Videos watched by a model: {len(watched)}, at most {minutes:.0f} minutes.",
        ]
        return Coverage(looked=looked, notes=notes)

    def about_x(self, x: XFound, about_events: int) -> list[str]:
        notes = []
        if x.reported:
            saved = sum(source.access is Access.PRIVATE_EXPORT for source in x.reported)
            notes.append(
                f"X: another tool's report gave {len(x.reported)} posts, {saved} of them from your "
                "bookmarks. X itself didn't confirm them."
            )
        if self.settings.use.paid_x_api:
            unlisted = sum(item.from_open_search for item in x.ranked)
            notes.append(
                f"X: our own paid searches found {x.collected} posts from this period. The best "
                f"{len(x.ranked)} were shown to the model, {unlisted} of them by accounts we don't "
                "list."
            )
        if self.settings.use.paid_x_search:
            notes.append(
                f"X: the paid Grok search added {len(x.discussions)} posts from discussions and "
                f"{about_events} about the chosen events."
            )
        return notes or ["X: no report came, and the paid searches are switched off."]

    def reports(self, about: About) -> Exported:
        """The reports of this week. Nothing is saved while there are none, so a later run looks."""
        path = f"{self.folder}/state/{self.prefix}-{about.name}.json"
        store = self.workspace.store
        done = load(store, path, Exported)
        if done is not None:
            return done
        files, gap = self.new_reports(about), self._gap(about)
        if not files:
            missing = Gap(source=about.label, reason=GapReason.NOT_THERE)
            return Exported(files=[], sources=[], gaps=[gap or missing])
        every = sources_of(store, about, files)
        limits = self.settings.limits
        most = limits.instagram_posts if about is INSTAGRAM else limits.reported_x_posts
        # On X only a post is evidence. What the tool says around the posts gives leads.
        useful = every if about is INSTAGRAM else [source for source in every if source.url]
        found = Exported(
            files=files,
            sources=useful[:most],
            notes=[source.text for source in every if source not in useful],
            found=len(every),
            gaps=[gap] if gap else [],
        )
        save(store, path, found)
        return found

    def new_reports(self, about: About) -> list[str]:
        """The week's reports that no edition before this one used."""
        store = self.workspace.store
        if self._brought is None:  # one look in the folder is enough for every tool
            now = self.workspace.now()
            self._brought = bring_in(self.workspace.open_reports, store, load_inbox_settings(), now)
        # A report belongs to its week, also when the edition was made earlier that Monday.
        until = max(self.manifest.until, self.manifest.started).astimezone(NEW_YORK).date()
        last = max(date.fromisoformat(self.manifest.week), until)
        return reports_up_to(store, about, last, self.used_reports(about))

    def _gap(self, about: About) -> Gap | None:
        return self._brought.gaps.get(about.label) if self._brought else None

    def used_reports(self, about: About) -> set[str]:
        """By other weeks, and by the edition that this one renews a part of."""
        week = self.manifest.week
        names = [name for name in edition_names(self.workspace) if name[:10] != week]
        manifests = [load_manifest(self.workspace, name) for name in names[-THEMES_FROM_EDITIONS:]]
        if self.manifest.based_on:
            manifests.append(load_manifest(self.workspace, self.manifest.based_on))
        used = (files_used(manifest, about) for manifest in manifests if manifest)
        return {file for files in used for file in files}

    def instagram(self, found: Exported) -> Material:
        """Claims from another tool's reports. Kept apart from the news from start to end."""
        return self.claims_of_posts("instagram-claims", "Instagram", found.sources)

    def claims_of_posts(self, name: str, event: str, posts: Sequence[Source]) -> Material:
        """The steps are called `name`-1 and so on, and the prompt is `name` too."""
        if not posts:
            return Material({}, {})
        writer = self.workspace.provider(Job.WRITE)
        claims = {}
        for number, group in enumerate(batched(posts, AT_ONCE), start=1):
            some = self.step(
                f"{name}-{number}",
                Claims,
                lambda g=group: extract_claims(writer, event, g, name.replace("-", "_")),
            )
            claims |= {claim.id: claim for claim in some.claims}
        sources = {source.id: source for source in posts}
        return Material(claims, sources, preferences=preferences_text(self.workspace.store))

    def spent(self) -> Spent:
        self.remember()
        books = self.workspace.books or self.workspace.store
        lines = cost_lines(self.manifest.services, self.workspace.accounts())
        return Spent(
            lines=[*lines, *collected_before(books, self.manifest.since, self.manifest.until)]
        )

    def earlier_themes(self) -> list[str]:
        names = [n for n in edition_names(self.workspace) if n[:10] < self.manifest.week]
        themes = []
        for name in names[-THEMES_FROM_EDITIONS:]:
            earlier = load_manifest(self.workspace, name)
            if earlier is None:
                continue
            path = f"{FOLDER}/{name}/state/{earlier.steps}-trends.json"
            saved = load(self.workspace.store, path, Trends)
            themes += [f"{name[:10]}: {theme.name}" for theme in (saved.themes if saved else [])]
        return themes

    def write(self, material: Material, instagram: Material) -> Drafted:
        provider = self.workspace.provider(Job.WRITE)
        writer = Writer(provider, material, self.settings.writing)
        public = Writer(provider, material.public, self.settings.writing)
        about_creators = Writer(provider, instagram, self.settings.writing)
        creators = None
        if instagram.claims:
            creators = self.step("creators", Report, about_creators.creators)
        learned = [p.text for s in creators.sections for p in s.passages] if creators else []
        return Drafted(
            creators=creators,
            report=self.step("report", Report, writer.report),
            summary=self.step("summary", Summary, writer.summary),
            trends=self.step("trends", Trends, writer.trends),
            learning=self.step("learning", Learning, writer.learning),
            experiments=self.step("experiments", Experiments, writer.experiments),
            # Ideas become posts and scripts, so what the owner saved privately isn't in them.
            ideas=self.step("ideas", Ideas, lambda: public.ideas(learned)),
            carousels=self.step(
                "carousels",
                CarouselIdeas,
                lambda: public.carousels(looks_in_words(), presentation(instagram)),
            ),
            newsletter=self.step("newsletter", Newsletter, public.newsletter),
        )

    def put(self, name: str, content: bytes) -> None:
        """Delivers one file and saves its receipt at once."""
        path = f"{self.folder}/{name}"
        done = deliver(self.workspace.store, path, content, self.manifest.files, name)
        if done is Delivered.KEPT_EDIT:
            if name not in self.manifest.kept_edits:
                self.manifest.kept_edits.append(name)
        else:
            self.manifest.files[name] = checksum(content)
        self.remember()

    def deliver(self, files: dict[str, str], wanted: tuple[str, ...], sources_file: str) -> None:
        if problems := file_problems(files, wanted, sources_file):
            raise OwnerError(f"The edition failed its last check: {'; '.join(problems)}")
        for name, text in files.items():
            self.put(name, text.encode())

    def finish_edition(self) -> Outcome:
        manifest = self.manifest
        on_x, reported = self.reports(X), self.reports(INSTAGRAM)
        # A search query leaves the house, so nothing the owner saved privately is a lead.
        open_posts = [source for source in on_x.sources if source.is_open]
        leads = [*on_x.notes, *(source.text for source in [*open_posts, *reported.sources])]
        material, gaps, manifest.claims_dropped = self.gather(
            manifest.since,
            manifest.until,
            [lead[:LEAD_LENGTH] for lead in leads],
            on_x.sources,
        )
        manifest.x_files = on_x.files
        manifest.gaps = [*gaps, *on_x.gaps, *reported.gaps]
        manifest.claims, manifest.sources_read = len(material.claims), len(material.sources)
        manifest.events = len({claim.event for claim in material.claims.values()})
        if not material.claims:
            manifest.stage = Stage.NO_EVIDENCE
            self.remember()
            return Outcome.NO_EVIDENCE
        instagram = self.instagram(reported)
        manifest.instagram_files = reported.files
        drafted = self.write(material, instagram)
        # A step, so that a run that is started again writes the same file.
        spent = self.step("spent", Spent, self.spent)
        notes = [*manifest.coverage.notes]
        if reported.files:
            notes.insert(
                0,
                f"Instagram: {len(reported.files)} reports by another tool, with {reported.found} "
                f"posts and notes. {len(reported.sources)} were read. Nothing in them was checked "
                "on Instagram.",
            )
        kinds = Counter(material.sources[n].kind for n in citations(drafted, material.claims))
        looked = [
            line.model_copy(update={"cited": kinds[kind]})
            for kind, line in zip(PLACES, manifest.coverage.looked, strict=True)
        ]
        manifest.coverage = manifest.coverage.model_copy(update={"looked": looked})
        coverage = manifest.coverage.model_copy(update={"notes": notes, "cost": spent.lines})
        files = edition_files(drafted, material, manifest.gaps, coverage, instagram)
        self.deliver(files, FILES, "sources.jsonl")
        self.make_pdf()
        self.alert()
        self.delivered()
        return Outcome.DELIVERED

    def make_pdf(self) -> None:
        """The private PDF, from the files as they are now. An edition is still one without it."""
        try:
            self.write_pdf()
        except Exception as error:
            log_error(error)

    def write_pdf(self) -> None:
        workspace, store = self.workspace, self.workspace.store
        name = self.manifest.edition
        files = {f: (store.read(f"{self.folder}/{f}") or b"").decode() for f in FILES}
        # The same evidence as the files, with the owner's corrections. Instagram's is there too.
        evidence = private_material(store, name)
        wanted = replace(evidence, preferences=preferences_text(store))
        page = Weekly(
            manifest=self.manifest,
            files=files,
            material=evidence,
            reading=self.reading(wanted),
            spent=[
                f"{NAMES.get(a.service, a.service)}: {usd(a.spent)} charged this month, of the "
                f"{usd(a.limit)} you allow."
                for a in workspace.accounts()
            ],
            look=load_visual_settings(),
        ).page()
        content = workspace.printer().pdf(page)
        self.manifest.pdf = pdf_name(name)
        store.write(f"{self.folder}/{self.manifest.pdf}", content)
        self.remember()

    def reading(self, material: Material) -> ReadingList:
        """Chosen once. If no model can be asked, the most cited originals take its place."""

        def work() -> ReadingList:
            earlier = self._reading_before(material)
            return earlier or choose(lambda: self.workspace.provider(Job.WRITE), material)

        try:
            return self.step("reading", ReadingList, work)
        except OwnerError:
            return by_count(material)

    def _reading_before(self, material: Material) -> ReadingList | None:
        """The list of the edition this one renews, if there is nothing new to read since."""
        base = load_manifest(self.workspace, self.manifest.based_on or self.manifest.edition)
        if base is None or base.edition == self.manifest.edition:
            return None
        store, folder = self.workspace.store, f"{FOLDER}/{base.edition}"
        if readable(private_material(store, base.edition)) != readable(material):
            return None
        return load(store, f"{folder}/state/{base.steps}-reading.json", ReadingList)

    def delivered(self) -> None:
        use(self.workspace, self.manifest)  # first: only a delivered edition can count anyway
        self.manifest.stage = Stage.DELIVERED
        self.manifest.delivered = self.workspace.now()
        self.remember()
        write_history(self.workspace)
        self.forget_posts()

    def forget_posts(self) -> None:
        """Deletes the edition's copies of posts that didn't become evidence."""
        store, folder = self.workspace.store, f"{self.folder}/state"
        for name in store.names(folder):
            if name.endswith(tuple(f"-{about.name}.json" for about in EVERY)):
                reported = load(store, f"{folder}/{name}", Exported)
                if reported and (reported.sources or reported.notes):
                    empty = reported.model_copy(update={"sources": [], "notes": []})
                    save(store, f"{folder}/{name}", empty)
            elif name.endswith("-x.json"):
                found = load(store, f"{folder}/{name}", XFound)
                if found and found.sources:
                    nothing = {"reported": [], "ranked": [], "discussions": []}
                    save(store, f"{folder}/{name}", found.model_copy(update=nothing))

    def alert(self) -> None:
        """The week's one email about its edition."""

        def remember(record: AlertRecord | None) -> None:
            self.manifest.alert = record
            self.remember()

        if self.manifest.alert is None:
            subject, body, pdf = self.letter()
            now = self.workspace.now()
            send_once(self.workspace.alerts, subject, body, None, remember, now, pdf)

    def letter(self) -> tuple[str, str, Attachment | None]:
        """What the owner gets by email: five highlights, a link and the PDF."""
        manifest, store = self.manifest, self.workspace.store
        summary = (store.read(f"{self.folder}/executive-summary.md") or b"").decode()
        best = highlights(summary)[:5]
        content = store.read(f"{self.folder}/{manifest.pdf}") if manifest.pdf else None
        attached = content is not None and len(content) <= MOST_ATTACHED
        parts = ["\n\n".join(f"{n}. {h.title}\n   {h.point}" for n, h in enumerate(best, 1))]
        parts.append(f"Everything is in your private folder:\n{store.link(self.folder)}")
        if attached:
            parts.append("The whole edition is attached as a PDF.")
        elif content:
            parts.append(f"The PDF is too large to attach. It is in the folder: {manifest.pdf}")
        else:
            parts.append("The PDF couldn't be made this time. The files are complete.")
        notes = [f"Coverage gaps: {len(manifest.gaps)}. The PDF and the summary list them."]
        if manifest.services:
            notes.append(f"Charged for it: {usd(charged(manifest.services))}.")
        notes += warnings(self.workspace.accounts())
        body = "\n\n".join([*filter(None, parts), "\n".join(notes)]) + "\n"
        pdf = Attachment(manifest.pdf, content) if content and attached else None
        return f"{TITLE} — {in_words(manifest.edition)}", body, pdf

    def finish_late(self, late: Late) -> Outcome:
        """Adds what happened between an early edition and Monday evening, in its own file.

        The delivered files stay as they are, and there is no second alert.
        """
        self.prefix = LATE
        material, gaps, _ = self.gather(self.manifest.until, late.until)
        if material.claims:
            writer = Writer(self.workspace.provider(Job.WRITE), material, self.settings.writing)
            summary = self.step("summary", Summary, writer.summary)
            text = summary_file(summary, material, gaps)
            title = f"# Late additions, up to {late.until:%A %H:%M} New York time"
            files = {
                "late-sources.jsonl": ledger_file(material),
                "late-additions.md": text.replace("# This week in five minutes", title, 1),
            }
            self.deliver(files, tuple(files), "late-sources.jsonl")
        late.claims = len(material.claims)
        late.finished = True
        self.remember()
        self.forget_posts()
        return Outcome.LATE_ADDITIONS


def window(
    workspace: Workspace, edition: Edition, settings: ResearchSettings, scheduled: bool
) -> tuple[datetime, datetime]:
    """From the end of the last edition to now, or to 21:00 for the scheduled run."""
    now = workspace.now()
    start = edition.scheduled_start(settings.schedule.monday_start)
    until = start if scheduled and now >= start else now
    previous = latest_delivered(workspace, before=edition.id)
    since = (
        previous.covered_until
        if previous
        else until - timedelta(days=settings.schedule.first_edition_days)
    )
    return max(since, until - timedelta(days=settings.schedule.longest_window_days)), until


def revision_name(workspace: Workspace, edition: Edition) -> str:
    """The newest unfinished revision, or the next free one."""
    revisions = [n for n in edition_names(workspace) if n.startswith(f"{edition.id}-r")]
    manifest = load_manifest(workspace, revisions[-1]) if revisions else None
    if manifest and manifest.stage is not Stage.DELIVERED and not manifest.based_on:
        return manifest.edition
    return next_revision(workspace, edition.id)


def run_edition(
    workspace: Workspace,
    settings: ResearchSettings,
    sources: SourceSettings,
    scheduled: bool = False,
    revision: bool = False,
) -> tuple[Outcome, Manifest]:
    now = workspace.now()
    forget_old_reports(workspace.store, now.astimezone(NEW_YORK).date())
    edition = edition_for(now)
    name = revision_name(workspace, edition) if revision else edition.id
    manifest = load_manifest(workspace, name)
    if manifest is None:
        since, until = window(workspace, edition, settings, scheduled)
        manifest = Manifest(
            edition=name,
            mode=workspace.mode,
            since=since,
            until=until,
            started=now,
            kept_apart=True,
        )
    manifest.runs += 1
    if manifest.stage is Stage.NO_EVIDENCE:
        # Look again from the start. The saved steps only say that nothing was found.
        manifest.stage, manifest.steps = Stage.STARTED, f"try{manifest.runs}"
    run = Run(workspace, settings, sources, manifest, began=now)
    if manifest.stage is not Stage.DELIVERED:
        run.remember()
        return run.finish_edition(), manifest
    outcome = Outcome.ALREADY_DELIVERED
    start = edition.scheduled_start(settings.schedule.monday_start)
    if not revision and manifest.until < start <= now:
        manifest.late = manifest.late or Late(until=start)
        if not manifest.late.finished:
            outcome = run.finish_late(manifest.late)
    run.forget_posts()
    return outcome, manifest


def with_open_titles(
    chosen: Selection, headlines: Mapping[str, Candidate], private: Collection[str]
) -> Selection:
    """An event's title goes with its claims into public texts, and into searches.

    The model that wrote the titles saw the bookmarks, and may have used their words for any event.
    So in a week that has some, an event is named after its first open headline, a page's before a
    post's. An event without one keeps its title: all its claims are private too.
    """
    if not private:
        return chosen
    events = []
    for event in chosen.events:
        names = [headlines[n] for n in event.headline_ids if n not in private]
        names.sort(key=lambda item: item.kind is SourceKind.X_POST)
        title = names[0].title[:LONGEST_TITLE] if names else event.title
        events.append(event.model_copy(update={"title": title}))
    return Selection(events=events)


def files_used(manifest: Manifest, about: About) -> list[str]:
    return manifest.instagram_files if about is INSTAGRAM else manifest.x_files


def report_failure(workspace: Workspace, name: str, reason: str) -> None:
    """One failure alert for an edition. It names the kind of problem and quotes nothing."""
    manifest = load_manifest(workspace, name)

    def remember(record: AlertRecord | None) -> None:
        if manifest:
            manifest.failure_alert = record
            save(workspace.store, manifest_path(name), manifest)

    send_once(
        workspace.alerts,
        f"Research edition {name} needs attention",
        f"{reason}\n\nWhat was finished is saved. Start the same run again to continue.\n",
        manifest.failure_alert if manifest else None,
        remember,
        workspace.now(),
    )
