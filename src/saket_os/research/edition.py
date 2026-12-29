"""Runs one edition from start to finish, and picks up where an interrupted run stopped."""

import re
from collections import Counter
from collections.abc import Callable, Sequence
from contextlib import suppress
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from enum import StrEnum
from itertools import batched

from pydantic import BaseModel, Field

from saket_os.alerts import AlertRecord, send_once
from saket_os.costs import charged, collected_before, cost_lines, usd, warnings
from saket_os.decisions import accepted_decisions
from saket_os.editions import NEW_YORK, Edition, edition_for
from saket_os.errors import OwnerError
from saket_os.evidence import Access, Record, Source, SourceKind
from saket_os.inbox.settings import load_inbox_settings
from saket_os.preferences import preferences_text
from saket_os.providers import Provider, Usage
from saket_os.research.answers import (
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
from saket_os.research.instagram import forget_old_reports, reports_up_to, sources_of
from saket_os.research.reports import LABEL, bring_in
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
from saket_os.research.writing import (
    FILES,
    Coverage,
    Drafted,
    Looked,
    Material,
    Writer,
    citations,
    creators_file,
    edition_files,
    file_problems,
    ledger_file,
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
from saket_os.settings import Job
from saket_os.store import Delivered, checksum, deliver, load, save
from saket_os.usage import Line, merged
from saket_os.workspace import Workspace

FOLDER = "editions"
EDITION_NAME = re.compile(r"\d{4}-\d{2}-\d{2}(-r\d+)?")
THEMES_FROM_EDITIONS = 4
LATE = "late"  # the steps of what is added on Monday evening to an early edition
LATER_X = "x-later"  # the steps of posts that are added to a finished edition
LATE_REPORT = "late-report"  # the steps of an Instagram report that came after the edition
LEAD_LENGTH = 600


class Stage(StrEnum):
    STARTED = "started"
    NO_EVIDENCE = "no_evidence"
    DELIVERED = "delivered"


class Outcome(StrEnum):
    DELIVERED = "delivered"
    ALREADY_DELIVERED = "already_delivered"
    LATE_ADDITIONS = "late_additions"
    NO_EVIDENCE = "no_evidence"


AT_ONCE = 8  # posts on Instagram in one request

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
    """What another tool reported about Instagram."""

    files: list[str]
    sources: list[Source]
    found: int = 0  # posts in the files, before the limit
    gaps: list[Gap] = Field(default_factory=list)


class XFound(Record):
    """The best posts of the period, from the X API and from Grok, before any story is chosen."""

    ranked: list[Ranked]
    discussions: list[Source]
    collected: int  # posts of the period, from every search so far
    gaps: list[Gap]

    @property
    def sources(self) -> list[Source]:
        return [*(as_source(item.post) for item in self.ranked), *self.discussions]


class UsageLine(Record):
    calls: int
    input_tokens: int
    output_tokens: int
    cost_usd: Decimal


class Late(Record):
    until: datetime
    finished: bool = False
    claims: int = 0


class Manifest(Record):
    edition: str
    mode: str
    since: datetime
    until: datetime
    stage: Stage = Stage.STARTED
    steps: str = "main"  # which saved steps belong to the edition
    started: datetime
    delivered: datetime | None = None
    runs: int = 0
    minutes: float = 0
    headlines: int = 0
    events: int = 0
    sources_read: int = 0
    claims: int = 0
    claims_dropped: int = 0
    coverage: Coverage = Field(default_factory=Coverage)
    gaps: list[Gap] = Field(default_factory=list)
    usage: dict[str, UsageLine] = Field(default_factory=dict)
    files: dict[str, str] = Field(default_factory=dict)  # name and checksum, as delivered
    kept_edits: list[str] = Field(default_factory=list)
    alert: AlertRecord | None = None
    failure_alert: AlertRecord | None = None
    late: Late | None = None
    instagram_files: list[str] = Field(default_factory=list)  # the reports that it used
    services: list[Line] = Field(default_factory=list)  # every service that it used
    x_added: bool = False  # posts from X that joined it after it was finished
    x_tries: int = 0  # tries to add them that gave nothing

    @property
    def covered_until(self) -> datetime:
        """Late news without a supported claim is left for the next edition to try again."""
        late = self.late
        return late.until if late and late.finished and late.claims else self.until


def manifest_path(name: str) -> str:
    return f"{FOLDER}/{name}/manifest.json"


def later_x(number: int) -> str:
    return f"{LATER_X}-{number}" if number else LATER_X


def edition_names(workspace: Workspace) -> list[str]:
    return [name for name in workspace.store.names(FOLDER) if EDITION_NAME.fullmatch(name)]


def load_manifest(workspace: Workspace, name: str) -> Manifest | None:
    return load(workspace.store, manifest_path(name), Manifest)


def latest_delivered(workspace: Workspace, before: str = "9999") -> Manifest | None:
    for name in reversed(edition_names(workspace)):
        if name[:10] < before:
            manifest = load_manifest(workspace, name)
            if manifest and manifest.stage is Stage.DELIVERED:
                return manifest
    return None


def missing_edition(workspace: Workspace) -> Edition | None:
    """This week's edition, if the last one came and this one is late. GitHub can drop a run."""
    now = workspace.now()
    week = edition_for(now)
    late_from = datetime.combine(week.monday + timedelta(days=1), time(12), NEW_YORK)
    if now < late_from:
        return None
    before = (week.monday - timedelta(days=7)).isoformat()
    newest = latest_delivered(workspace)
    # Only the week before: if the schedule is switched off, this must not go on for ever.
    return week if newest and newest.edition[:10] == before else None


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

    def on_x(self, since: datetime, until: datetime) -> XFound:
        workspace, settings = self.workspace, self.settings
        if not settings.use.x:
            forget_old(workspace.store, workspace.now())
            off = Gap(source="X", reason=GapReason.SWITCHED_OFF)
            return XFound(ranked=[], discussions=[], collected=0, gaps=[off])
        now, store = workspace.now(), workspace.store
        run = discover(workspace.x, store, self.sources.x, now, counted_at=until)
        ranked = best_posts(store, self.sources.x, settings.x, since, until)
        found = XFound(
            ranked=ranked,
            discussions=[],
            collected=len(posts_between(store, since, until)),
            gaps=run.gaps,
        )
        if self.prefix == LATE:  # a second paid look at the same week isn't worth it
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

    def posts(self, chosen: Selection, since: datetime, until: datetime) -> Posts:
        """A step of its own, so that an interrupted run doesn't pay for the search again."""
        x, gaps = self.optional_provider(
            Job.SEARCH_X, self.settings.use.x, "Posts about the events"
        )
        if x is None:
            return Posts(posts={}, gaps=gaps)
        titles = [event.title for event in chosen.events]
        try:
            found = search_x(x, titles, self.settings, since, until)
        except OwnerError:
            failed = Gap(source="Posts about the events", reason=GapReason.PROVIDER_FAILED)
            return Posts(posts={}, gaps=[failed])
        said = self.said_by_x([post for some in found.values() for post in some])
        found = {n: [r for p in some if (r := said.get(p.id, p))] for n, some in found.items()}
        nothing = Gap(source="Posts about the events", reason=GapReason.NOTHING_FOUND)
        return Posts(posts=found, gaps=[] if found else [nothing])

    def gather(
        self, since: datetime, until: datetime, leads: Sequence[str] = ()
    ) -> tuple[Material, list[Gap], int]:
        """Everything up to checked claims."""
        headlines = self.step("headlines", Collected, lambda: self.headlines(since, until, leads))
        self.manifest.headlines = max(self.manifest.headlines, len(headlines.items))
        x = self.step("x", XFound, lambda: self.on_x(since, until))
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
        chosen = self.step("events", Selection, lambda: select(writer, items, known, self.settings))
        read = self.step("sources", Read, lambda: self.read(chosen, everything, x.sources, videos))
        first = self.step("first-sources", FirstSources, lambda: self.first(chosen, read))
        posts = self.step("posts", Posts, lambda: self.posts(chosen, since, until))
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
        if self.prefix != LATE:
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
            f"X: searches found {x.collected} posts from this period. The best {len(x.ranked)} "
            f"were shown to the model, {sum(item.from_open_search for item in x.ranked)} of them "
            f"by accounts we don't list. Grok added {len(x.discussions)} from discussions and "
            f"{len(about_events)} about the chosen events.",
            f"Videos watched by a model: {len(watched)}, at most {minutes:.0f} minutes.",
        ]
        return Coverage(looked=looked, notes=notes)

    def reports(self) -> Exported:
        """The reports of this week. Nothing is saved while there are none, so a later run looks."""
        path = f"{self.folder}/state/{self.prefix}-instagram.json"
        store, now = self.workspace.store, self.workspace.now()
        done = load(store, path, Exported)
        if done is not None:
            return done
        brought = bring_in(self.workspace.open_reports, store, load_inbox_settings(), now)
        monday = date.fromisoformat(self.manifest.edition[:10])
        last = max(monday, self.manifest.until.astimezone(NEW_YORK).date())
        files = reports_up_to(store, last, self.used_by_other_weeks())
        if not files:
            missing = Gap(source=LABEL, reason=GapReason.NOT_THERE)
            return Exported(files=[], sources=[], gaps=brought.gaps or [missing])
        every = sources_of(store, files)
        found = Exported(
            files=files,
            sources=every[: self.settings.limits.instagram_posts],
            found=len(every),
            gaps=brought.gaps,
        )
        save(store, path, found)
        return found

    def used_by_other_weeks(self) -> set[str]:
        week = self.manifest.edition[:10]
        names = [name for name in edition_names(self.workspace) if name[:10] != week]
        manifests = [load_manifest(self.workspace, name) for name in names[-THEMES_FROM_EDITIONS:]]
        return {file for manifest in manifests if manifest for file in manifest.instagram_files}

    def instagram(self, found: Exported) -> Material:
        """Claims from another tool's reports. Kept apart from the news from start to end."""
        if not found.sources:
            return Material({}, {})
        writer = self.workspace.provider(Job.WRITE)
        claims = {}
        for number, group in enumerate(batched(found.sources, AT_ONCE), start=1):
            some = self.step(
                f"instagram-claims-{number}",
                Claims,
                lambda g=group: extract_claims(writer, "Instagram", g, "instagram_claims"),
            )
            claims |= {claim.id: claim for claim in some.claims}
        sources = {source.id: source for source in found.sources}
        return Material(claims, sources, preferences=preferences_text(self.workspace.store))

    def spent(self) -> Spent:
        self.remember()
        books = self.workspace.books or self.workspace.store
        lines = cost_lines(self.manifest.services, self.workspace.accounts())
        return Spent(
            lines=[*lines, *collected_before(books, self.manifest.since, self.manifest.until)]
        )

    def earlier_themes(self) -> list[str]:
        names = [n for n in edition_names(self.workspace) if n[:10] < self.manifest.edition[:10]]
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
            ideas=self.step("ideas", Ideas, lambda: writer.ideas(learned)),
            newsletter=self.step("newsletter", Newsletter, writer.newsletter),
        )

    def put(self, name: str, text: str) -> None:
        """Delivers one file and saves its receipt at once."""
        content = text.encode()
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
            self.put(name, text)

    def finish_edition(self) -> Outcome:
        manifest = self.manifest
        reported = self.reports()
        leads = [source.text[:LEAD_LENGTH] for source in reported.sources]
        material, gaps, manifest.claims_dropped = self.gather(manifest.since, manifest.until, leads)
        manifest.gaps = [*gaps, *reported.gaps]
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
        self.alert()
        manifest.stage = Stage.DELIVERED
        manifest.delivered = self.workspace.now()
        self.remember()
        self.forget_posts()
        return Outcome.DELIVERED

    def add_report(self) -> bool:
        """Adds an Instagram report that came after the edition, in its own files, once."""
        if self.manifest.instagram_files:
            return False
        self.prefix = LATE_REPORT
        found = self.reports()
        if not found.files:
            return False
        material = self.instagram(found)
        if material.claims:
            provider = self.workspace.provider(Job.WRITE)
            writer = Writer(provider, material, self.settings.writing)
            creators = self.step("creators", Report, writer.creators)
            files = {
                "instagram-sources.jsonl": ledger_file(material),
                "instagram-additions.md": creators_file(creators, material),
            }
            self.deliver(files, tuple(files), "instagram-sources.jsonl")
        self.manifest.instagram_files = found.files
        self.remember()
        return True

    def forget_posts(self) -> None:
        """Deletes the edition's copies of posts that didn't become evidence."""
        for steps in (self.manifest.steps, LATE_REPORT):
            path = f"{self.folder}/state/{steps}-instagram.json"
            reported = load(self.workspace.store, path, Exported)
            if reported and reported.sources:
                save(self.workspace.store, path, reported.model_copy(update={"sources": []}))
        later = [later_x(number) for number in range(self.manifest.x_tries + 1)]
        for steps in (self.manifest.steps, LATE, *later):
            path = f"{self.folder}/state/{steps}-x.json"
            found = load(self.workspace.store, path, XFound)
            if found and found.sources:
                empty = found.model_copy(update={"ranked": [], "discussions": []})
                save(self.workspace.store, path, empty)

    def alert(self) -> None:
        def remember(record: AlertRecord | None) -> None:
            self.manifest.alert = record
            self.remember()

        manifest = self.manifest
        body = (
            f"The edition for the week of {manifest.edition} is ready.\n\n"
            f"Open it: {self.workspace.store.link(self.folder)}\n\n"
            f"Coverage gaps: {len(manifest.gaps)}. The summary lists them.\n"
        )
        if manifest.services:
            body += f"Charged for it: {usd(charged(manifest.services))}.\n"
        body += "".join(f"{warning}\n" for warning in warnings(self.workspace.accounts()))
        send_once(
            self.workspace.alerts,
            f"Research edition {manifest.edition} is ready",
            body,
            manifest.alert,
            remember,
            self.workspace.now(),
        )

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
    numbers = sorted(int(name.rsplit("-r", 1)[1]) for name in revisions)
    newest = numbers[-1] if numbers else 1
    manifest = load_manifest(workspace, f"{edition.id}-r{newest}") if numbers else None
    if manifest and manifest.stage is not Stage.DELIVERED:
        return manifest.edition
    return f"{edition.id}-r{newest + 1}"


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
            edition=name, mode=workspace.mode, since=since, until=until, started=now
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
    if run.add_report():
        outcome = Outcome.LATE_ADDITIONS
    run.forget_posts()
    return outcome, manifest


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
