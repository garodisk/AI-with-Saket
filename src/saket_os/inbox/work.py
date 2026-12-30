"""Handles each thing in the inbox once: read it, check it, write its drafts."""

import plistlib
import re
import tempfile
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import StrEnum
from pathlib import Path

import trafilatura
from pydantic import Field

from saket_os.alerts import AlertRecord, AlertState, send_once
from saket_os.asking import ask, instructions
from saket_os.drafts.book import Kind as DraftKind
from saket_os.drafts.from_edition import writer_for
from saket_os.drafts.writing import DraftWriter
from saket_os.editions import NEW_YORK
from saket_os.errors import OwnerError, ServiceError
from saket_os.evidence import (
    Access,
    Claim,
    Confidence,
    Record,
    Source,
    SourceKind,
    as_material,
    claim_id,
    is_quoted,
    source_id,
    unsupported_numbers,
    without_links,
)
from saket_os.inbox.answers import NoteParts, Statement, StatementKind
from saket_os.inbox.folder import Inbox, Item, Kind, has_arrived
from saket_os.inbox.settings import InboxSettings
from saket_os.providers import ProviderError, Request
from saket_os.providers.base import CostlyError
from saket_os.research.answers import Audience
from saket_os.research.collect import Candidate
from saket_os.research.ledger import INBOX, home
from saket_os.research.outside import day_in, is_practice, save_export
from saket_os.research.reports import subject
from saket_os.research.settings import ResearchSettings
from saket_os.research.steps import SHORTEST_ARTICLE, Reader, extract_claims
from saket_os.research.writing import Material, ledger_file
from saket_os.safe_log import log_error
from saket_os.settings import Job
from saket_os.speech import Speech
from saket_os.store import Store, checksum, load, save
from saket_os.web import PageError, canonical_url, readable_text
from saket_os.workspace import Workspace

RECORD = f"{INBOX}/handled.json"
PROBLEM = "problem.md"
MOST_ATTEMPTS = 3
LINK = re.compile(r"https?://[^\s<>\"')\]]+")


class State(StrEnum):
    DRAFTED = "drafted"
    WAITING_FOR_VIDEO = "waiting_for_video"
    IN_VIDEO = "in_video"  # `saket video new` took it over
    READY_TO_USE = "ready_to_use"  # a picture, for a post, a visual or a video
    SAVED_FOR_RESEARCH = "saved_for_research"  # the next edition reads it
    NOTHING_TO_USE = "nothing_to_use"  # no opinion and no readable source
    UNSUPPORTED = "unsupported"
    FAILED = "failed"


class Handled(Record):
    id: str
    item: Item  # private: it has the owner's file name
    state: State
    attempts: int
    at: datetime
    alert: AlertRecord | None = None
    used_in: list[str] = Field(default_factory=list)  # what was made with it
    remark: str = ""  # where it came from, if that matters


class Log(Record):
    """Everything handled so far, by the content's own key."""

    items: dict[str, Handled] = Field(default_factory=dict)
    documents: dict[str, str] = Field(default_factory=dict)  # each state of a Google Doc: its text


def load_log(store: Store) -> Log:
    return load(store, RECORD, Log) or Log()


def find(store: Store, name: str) -> Handled:
    for handled in load_log(store).items.values():
        if handled.id == name:
            return handled
    raise OwnerError("There is no inbox item with that name")


@dataclass
class Handler:
    workspace: Workspace
    inbox: Inbox
    speech: Speech
    settings: InboxSettings
    research: ResearchSettings
    tell: bool = True  # no email, when the owner is there and sees how it ends
    unread: dict[str, Exception] = field(default_factory=dict)  # Google Docs that didn't open

    def run(self) -> Counter[State]:
        """Handles what is new and what failed before. Says how each one ended."""
        now, store = self.workspace.now(), self.workspace.store
        log = load_log(store)
        settle = timedelta(minutes=self.settings.settle_minutes)
        arrived = [item for item in self.inbox.items() if has_arrived(item, now, settle)]
        waiting = {
            item.fingerprint: item
            for item in self._with_text_read(arrived, log)
            if self._is_open(log.items.get(item.fingerprint))
        }
        # New things first, so that one that keeps failing can't hold them up.
        # What couldn't be read comes last: if that was an outage, the run ends there.
        order = sorted(waiting.items(), key=lambda p: (p[0] in self.unread, p[0] in log.items))
        done: Counter[State] = Counter()
        for key, item in order[: self.settings.most_items_per_run]:
            earlier = log.items.get(key)
            name = earlier.id if earlier else self.name_of(item, now)
            attempts = earlier.attempts + 1 if earlier else 1
            # Saved first, so that something that stops the whole program can't do it for ever.
            handled = Handled(id=name, item=item, state=State.FAILED, attempts=attempts, at=now)
            log.items[key] = handled
            save(store, RECORD, log)
            out_of_service = False
            try:
                if key in self.unread:
                    raise self.unread[key]
                handled.state = self.handle(name, item)
            except Exception as error:
                # One bad item must not hold up the rest. The log says where it went wrong.
                log_error(error)
                known = isinstance(error, OwnerError)
                # A plan's limit or an outage isn't the item's fault, and would stop the rest too.
                out_of_service = is_out_of_service(error)
                if out_of_service:
                    handled.attempts -= 1
                else:
                    self._write(name, PROBLEM, f"{error if known else 'Something unexpected'}\n")
            save(store, RECORD, log)
            done[handled.state] += 1
            if out_of_service:
                break
        if self.tell:
            self._alert(log)
        else:
            for key, _ in order:
                log.items[key].alert = AlertRecord(state=AlertState.NOT_NEEDED, at=now)
            save(store, RECORD, log)
        return done

    def _with_text_read(self, items: Sequence[Item], log: Log) -> list[Item]:
        """Gives each Google Doc the fingerprint of its words. An empty one hasn't arrived yet."""
        found, out_of_service = [], False
        for item in items:
            if item.exported:
                if item.fingerprint not in log.documents:
                    if out_of_service:
                        continue  # each would wait as long again. The next run reads them
                    try:
                        text = self._words_of(item).strip()
                    except (OwnerError, UnicodeDecodeError) as error:
                        self.unread[item.fingerprint] = error  # it fails in its turn, by itself
                        out_of_service = is_out_of_service(error)
                        found.append(item)
                        continue
                    if not text:
                        continue
                    log.documents[item.fingerprint] = checksum(text.encode())
                    log.items.pop(item.fingerprint, None)  # it failed before, without its words
                item = item.model_copy(update={"fingerprint": log.documents[item.fingerprint]})
            found.append(item)
        return found

    @staticmethod
    def _is_open(earlier: Handled | None) -> bool:
        return earlier is None or (
            earlier.state is State.FAILED and earlier.attempts < MOST_ATTEMPTS
        )

    @staticmethod
    def name_of(item: Item, now: datetime) -> str:
        day = now.astimezone(NEW_YORK).date()
        return f"{INBOX}-{day}-{checksum(item.fingerprint.encode())[:8]}"

    def _alert(self, log: Log) -> None:
        ready = [
            handled
            for handled in log.items.values()
            if handled.alert is None
            and (handled.state is not State.FAILED or handled.attempts >= MOST_ATTEMPTS)
        ]
        if not ready:
            return

        def remember(record: AlertRecord | None) -> None:
            for handled in ready:
                handled.alert = record
            save(self.workspace.store, RECORD, log)

        counts = Counter(handled.state for handled in ready)
        lines = [f"{state.value.replace('_', ' ')}: {count}" for state, count in counts.items()]
        body = "\n".join([*lines, "", self.workspace.store.link("drafts")])
        send_once(
            self.workspace.alerts,
            f"Your inbox: {len(ready)} new",
            body,
            None,
            remember,
            self.workspace.now(),
        )

    # One item

    def handle(self, name: str, item: Item) -> State:
        if item.kind is Kind.CLIP:
            return State.WAITING_FOR_VIDEO
        if item.kind is Kind.PICTURE:
            return State.READY_TO_USE
        if item.kind is Kind.UNSUPPORTED or (item.kind is Kind.REPORT and is_practice(item.name)):
            return State.UNSUPPORTED
        store = self.workspace.store
        if item.kind is Kind.REPORT:
            text = self._text(item, self.settings.max_export_characters)
            now = self.workspace.now()
            day = day_in(item.name) or now.astimezone(NEW_YORK).date()
            save_export(store, subject(item.name), item.name, text, day, now)
            return State.SAVED_FOR_RESEARCH
        if store.read(f"{home(name)}/sources.jsonl") is None:  # else an earlier try got this far
            text = self._text(item, self.settings.max_note_characters)
            material, unchecked, unread = self._understand(text)
            self._write(name, "original.txt", text)
            self._write(name, "summary.md", summary_file(item, material, unchecked, unread))
            if not material.claims:
                if unread:
                    raise OwnerError("A link couldn't be opened, and there was nothing else to use")
                return State.NOTHING_TO_USE
            self._write(name, "sources.jsonl", ledger_file(material))
        self._draft(writer_for(self.workspace, name))
        return State.DRAFTED

    def _write(self, name: str, file: str, text: str) -> None:
        self.workspace.store.write(f"{home(name)}/{file}", text.encode())

    def _text(self, item: Item, longest: int) -> str:
        if item.size > self.settings.max_file_megabytes * 1_000_000:
            raise OwnerError("The file is larger than config/inbox.toml allows")
        text = self._words_of(item).strip()
        if not text:
            raise OwnerError("The file has no words in it")
        if len(text) > longest:
            raise OwnerError("The note is longer than config/inbox.toml allows")
        return text

    def _words_of(self, item: Item) -> str:
        with tempfile.TemporaryDirectory() as folder:
            suffix = ".txt" if item.exported else Path(item.name).suffix.lower()
            place = Path(folder) / f"item{suffix}"
            try:
                self.inbox.fetch(item, place)
            except ServiceError as error:
                if error.for_good:  # this item's fault, so it must not hold up the others
                    raise OwnerError(str(error)) from None
                raise
            if item.kind is Kind.VOICE:
                return self.speech.transcribe(place).text
            return note_text(place)

    def _understand(self, text: str) -> tuple[Material, list[str], list[str]]:
        """The claims it supports, the owner's facts that nobody checked, and unread links."""
        found = (canonical_url(link.rstrip(".,;:!?")) for link in LINK.findall(text))
        links = list(dict.fromkeys(filter(None, found)))
        most = self.settings.most_links_per_item
        words = LINK.sub("", text).strip()
        claims: dict[str, Claim] = {}
        sources: dict[str, Source] = {}
        unchecked: list[str] = []
        unread = links[most:]
        pages = []
        for link in links[:most]:
            page = self._read(link)
            if page is None:
                unread.append(link)
            else:
                pages.append(page)
        if pages:
            read = extract_claims(self.workspace.provider(Job.WRITE), "From the inbox", pages)
            claims |= {claim.id: claim for claim in read.claims}
            sources |= {page.id: page for page in pages}
        if words:
            note, own, unchecked = self._own_words(words)
            claims |= own
            sources[note.id] = note
        return Material(claims, sources), unchecked, unread

    def _read(self, link: str) -> Source | None:
        now = self.workspace.now()
        about = Candidate(
            id=source_id(link),
            url=link,
            title=link,
            publisher=link.split("/")[2],
            author="",
            published=now,
            observed=now,
            kind=SourceKind.WEB,
            snippet="",
        )
        if link.startswith("https://youtube.com/watch"):
            video = self.workspace.provider(Job.WATCH_VIDEO)
            about = about.model_copy(update={"kind": SourceKind.VIDEO, "title": "YouTube video"})
            source = Reader(self.workspace.web, self.research, video, now).read(about)
            found = source if source.access is Access.MODEL_NOTES else None
        else:
            found = self._page(about)
        # The page's own date isn't known, so none is claimed.
        return found.model_copy(update={"published": None}) if found else None

    def _page(self, about: Candidate) -> Source | None:
        try:
            page = self.workspace.web.get(about.url)
        except PageError:
            return None
        text = readable_text(page, self.research.limits.characters_per_source)
        if len(text) < SHORTEST_ARTICLE:
            return None
        html = page.content.decode(errors="replace")
        details = trafilatura.extract_metadata(html, default_url=about.url)
        title, site, author = (
            (details.title, details.sitename, details.author) if details else (None, None, None)
        )
        return Source(
            id=about.id,
            url=about.url,
            title=title or about.title,
            publisher=site or about.publisher,
            author=author or "",
            published=None,
            observed=about.observed,
            kind=about.kind,
            access=Access.FULL_TEXT,
            text=text,
        )

    def _own_words(self, words: str) -> tuple[Source, dict[str, Claim], list[str]]:
        note = Source(
            id=f"s-{checksum(words.encode())[:10]}",
            url="",
            title="Your note",
            publisher="You",
            author="",
            published=None,
            observed=self.workspace.now(),
            kind=SourceKind.OWNER,
            access=Access.OWN_WORDS,
            text=words,
        )
        answer = ask(
            self.workspace.provider(Job.WRITE),
            Request(instructions("note"), NoteParts, as_material(note=words)),
            lambda parts: [
                f"Part {number}: {problem}"
                for number, statement in enumerate(parts.statements, start=1)
                if (problem := _statement_problem(statement, words))
            ],
        )
        parts = without_links(answer.data)
        kept = [s for s in parts.statements if not _statement_problem(s, words)]
        own = {}
        for statement in kept:
            if statement.kind is StatementKind.FACT:
                continue
            name = claim_id(note.id, statement.text)
            own[name] = Claim(
                id=name,
                text=statement.text,
                source_id=note.id,
                quote=statement.quote,
                confidence=Confidence.HIGH,
                caveat=f"The owner's own {statement.kind.value}.",
                event=parts.title,
            )
        return note, own, [s.quote for s in kept if s.kind is StatementKind.FACT]

    def _draft(self, writer: DraftWriter) -> None:
        """Adds what is missing. Counts of zero are skipped."""
        wanted = self.settings.drafts
        for kind, count, setting in (
            (DraftKind.LINKEDIN_POST, wanted.linkedin_posts, "linkedin_posts"),
            (DraftKind.X_POST, wanted.x_posts, "x_posts"),
        ):
            if count:
                limits = getattr(writer.settings, setting).model_copy(update={"count": count})
                writer.settings = writer.settings.model_copy(update={setting: limits})
                writer.posts(kind, [])
        if wanted.video_scripts and not writer.has("script-1"):
            idea = {"about": "Make the one point of the owner's note, or of the page they sent."}
            writer.script("script-1", dict(idea), wanted.script_language, Audience.GENERAL)


def is_out_of_service(error: Exception) -> bool:
    """A model that answered badly was reachable, so that counts as a real try."""
    return isinstance(error, ServiceError | ProviderError) and not isinstance(error, CostlyError)


def _statement_problem(statement: Statement, note: str) -> str | None:
    if not is_quoted(statement.quote, note):
        return "its quoted words aren't in the note. Copy at least three of them exactly"
    if unsupported_numbers(statement.text, [statement.quote]):
        return "it has a number that the quoted words don't"
    return None


def note_text(file: Path) -> str:
    """The words in a note. Links saved by a Mac or Windows come as small files of their own."""
    content = file.read_bytes()
    if file.suffix == ".webloc":
        try:
            return str(plistlib.loads(content)["URL"])
        except (plistlib.InvalidFileException, KeyError, ValueError):
            raise OwnerError("The saved link couldn't be read") from None
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise OwnerError("The note isn't plain text") from None
    if file.suffix == ".url":
        found = re.search(r"^URL=(\S+)", text, re.MULTILINE)
        return found[1] if found else ""
    return text


def own_sources(material: Material) -> set[str]:
    return {name for name, s in material.sources.items() if s.kind is SourceKind.OWNER}


def summary_file(
    item: Item, material: Material, unchecked: Sequence[str], unread: Sequence[str]
) -> str:
    own = own_sources(material)
    views = [c.text for c in material.claims.values() if c.source_id in own]
    facts = [
        f"{c.text} ([source]({material.sources[c.source_id].url}))"
        for c in material.claims.values()
        if c.source_id not in own
    ]
    parts = [f"# From your inbox: {item.name}"]
    for heading, lines in (
        ("What you think or did", views),
        ("What the links say", facts),
        ("Check these first. They have no source, so no draft uses them", unchecked),
        ("Not read. Paste the text into a note, or send fewer links at a time", unread),
    ):
        if lines:
            parts += [f"## {heading}", "\n".join(f"- {line}" for line in lines)]
    return "\n\n".join(parts) + "\n"
